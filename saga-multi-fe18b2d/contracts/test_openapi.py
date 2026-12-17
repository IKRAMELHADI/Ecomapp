"""Contract publication checks, deliberately outside DB integration fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import export_openapi as export


def expand(schema, document):
    if isinstance(schema, list):
        return [expand(v, document) for v in schema]
    if not isinstance(schema, dict):
        return schema
    if "$ref" in schema:
        target = document
        for key in schema["$ref"].removeprefix("#/").split("/"):
            target = target[key]
        return expand(target, document)
    return {k: expand(v, document) for k, v in schema.items()}


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.documents = export.build_documents()

    def test_published_contracts_are_current_and_valid(self):
        export.publish(self.documents, export.DESTINATION, check=True)
        for document in self.documents.values():
            export.validate_document(document)

    def test_missing_and_stale_exports_are_rejected_without_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder)
            with self.assertRaisesRegex(RuntimeError, "Missing or stale"):
                export.publish(self.documents, destination, check=True)
            self.assertEqual(list(destination.iterdir()), [])
            export.publish(self.documents, destination)
            path = destination / "payments.yaml"
            path.write_text("stale", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "payments"):
                export.publish(self.documents, destination, check=True)
            self.assertEqual(path.read_text(encoding="utf-8"), "stale")

    def test_unresolved_reference_is_rejected(self):
        document = deepcopy(self.documents["orders"])
        document["paths"]["/v1/orders"]["post"]["requestBody"]["content"]["application/json"]["schema"] = {
            "$ref": "#/components/schemas/Missing"}
        with self.assertRaisesRegex(ValueError, "Unresolved OpenAPI reference"):
            export.validate_document(document)

    def test_inventory_operations_match_real_controllers(self):
        directory = ROOT / "services/stock-service/src/main/java/fr/aquasave/inventory/controller"
        actual = set()
        for name in ("InventoryController.java", "ReservationController.java"):
            actual.update((path, method.lower()) for method, path in re.findall(
                r'@(Get|Post|Put)Mapping\("([^"]+)"\)', (directory / name).read_text(encoding="utf-8")))
        published = {(path, method) for path, operations in self.documents["inventory"]["paths"].items()
                     for method in operations if path.startswith("/v1/") and method in {"get", "post", "put"}}
        self.assertEqual(actual, published)
        self.assertEqual(len(actual), 11)
        self.assertIn(("/v1/reservations/{id}/restore", "post"), actual)
        self.assertEqual(self.documents["inventory"]["paths"]["/v1/inventory/allocation/compare"]["post"]["x-required-scope"], "inventory:read")

    def test_inventory_lot2_allocation_and_automatic_reservation_contract(self):
        document = self.documents["inventory"]
        schemas = document["components"]["schemas"]
        self.assertNotIn("warehouse_id", schemas["CreateReservation"]["required"])
        self.assertIn("warehouse_id", schemas["CreateReservation"]["properties"])
        request = schemas["AllocationRecommendationRequest"]
        self.assertEqual(set(request["required"]), {"product_id", "quantity"})
        self.assertEqual(set(request["properties"]), {"product_id", "quantity", "strategy"})
        self.assertEqual(request["properties"]["strategy"]["enum"],
                         ["FIRST_FIT", "MAX_AVAILABLE", "SMARTSTOCK", None])
        response = schemas["AllocationRecommendationResponse"]
        self.assertEqual(set(response["properties"]), {
            "recommended_warehouse_id", "strategy", "score", "candidates",
            "excluded_candidates", "available_before", "available_after",
            "risk_level", "score_breakdown"})
        candidate = schemas["AllocationCandidate"]
        self.assertEqual(set(candidate["properties"]), {
            "rank", "warehouse_id", "warehouse_name", "eligible", "exclusion_reason",
            "available_quantity", "product_quantity", "reserved_quantity",
            "capacity_units", "free_capacity_units", "criteria", "score",
            "risk_level", "score_breakdown"})
        self.assertEqual(set(candidate["properties"]["criteria"]["properties"]), {
            "availability", "capacity_headroom", "unreserved_ratio",
            "remaining_after_reservation", "inter_warehouse_balance",
            "stockout_resilience"})
        operations = {path: methods for path, methods in document["paths"].items()
                      if path.startswith("/v1/")}
        self.assertEqual(operations["/v1/inventory/allocation/recommend"]["post"]
                         ["x-required-scope"], "inventory:read")
        self.assertEqual(operations["/v1/reservations"]["post"]
                         ["x-required-scope"], "inventory:write")

    def test_inventory_schemas_match_dto_fields_and_integer_constraints(self):
        directory = ROOT / "services/stock-service/src/main/java/fr/aquasave/inventory/dto"
        schemas = self.documents["inventory"]["components"]["schemas"]
        for java, name in {"CreateWarehouseRequest": "CreateWarehouse", "CreateStockRequest": "CreateStock",
                           "UpdateStockRequest": "UpdateStock", "CreateReservationRequest": "CreateReservation",
                           "WarehouseResponse": "Warehouse", "StockResponse": "Stock",
                           "ReservationResponse": "Reservation"}.items():
            source = (directory / f"{java}.java").read_text(encoding="utf-8").split("public record", 1)[1]
            fields = re.findall(r'(?:@JsonProperty\("([^"]+)"\)\s*)?(?:@\w+(?:\([^)]*\))?\s+)*(int|Integer|String|UUID)\s+(\w+)', source)
            properties = expand(schemas[name], self.documents["inventory"])["properties"]
            self.assertEqual({alias or field for alias, _, field in fields}, set(properties), java)
            for alias, field_type, field in fields:
                schema = properties[alias or field]
                if field_type in {"int", "Integer"}:
                    self.assertEqual(schema["type"], "integer")
                    self.assertEqual(schema["format"], "int32")
                if field_type == "UUID":
                    self.assertEqual(schema["format"], "uuid")
            if java.endswith("Request"):
                self.assertFalse(schemas[name]["additionalProperties"])
                for match in re.finditer(r'((?:@\w+(?:\([^)]*\))?\s*)*)(Integer|String)\s+(\w+)', source):
                    annotations, _, field = match.groups()
                    alias = re.search(r'@JsonProperty\("([^"]+)"\)', annotations)
                    key = alias.group(1) if alias else field
                    if "@NotNull" in annotations or "@NotBlank" in annotations:
                        self.assertIn(key, schemas[name]["required"])
                    if "@PositiveOrZero" in annotations:
                        self.assertEqual(properties[key]["minimum"], 0)
                    elif "@Positive" in annotations:
                        self.assertEqual(properties[key]["minimum"], 1)

    def test_identifiers_and_state_contracts(self):
        for service, schema, fields in (("orders", "OrderResponse", ("order_id", "payment_id")),
                                         ("payments", "PaymentResponse", ("id", "order_id"))):
            properties = self.documents[service]["components"]["schemas"][schema]["properties"]
            for name in fields:
                node = properties[name]
                integer = next((v for v in node.get("anyOf", []) if v.get("type") == "integer"), node)
                self.assertEqual((integer["format"], integer["minimum"], integer["maximum"]), ("int32", 1, 2147483647))
        properties = self.documents["orders"]["components"]["schemas"]["OrderResponse"]["properties"]
        self.assertEqual(properties["reservation_id"]["anyOf"][0]["format"], "uuid")
        self.assertIn("released", properties["stage"]["enum"])
        self.assertIn("payment_failed", properties["status"]["enum"])

    def test_api_surface_does_not_invent_future_features(self):
        self.assertEqual(set(self.documents["orders"]["paths"]["/v1/orders"]), {"post", "get"})
        for document in self.documents.values():
            self.assertEqual(document["security"], [{"gatewayJWT":[]}])
            for path in ("/health", "/ready", "/metrics"):
                self.assertEqual(document["paths"][path]["get"]["security"], [])
            self.assertIn("503",document["paths"]["/ready"]["get"]["responses"])
            for path, methods in document["paths"].items():
                if path.startswith("/v1/"):
                    for operation in methods.values():
                        self.assertTrue({"401","403"} <= operation["responses"].keys())
        header = self.documents["orders"]["paths"]["/v1/orders"]["post"]["responses"]["503"]["headers"]["Retry-After"]
        self.assertEqual(header["schema"]["enum"], ["1"])

    def test_documented_json_examples_match_published_schemas(self):
        guide = (ROOT / "docs/integration-contracts-ameni.md").read_text(encoding="utf-8")
        samples = re.findall(r'<!-- schema: (\w+)\.(\w+) -->\s*\x60{3}json\s*(.*?)\s*\x60{3}', guide, re.S)
        self.assertGreaterEqual(len(samples), 8)
        for service, name, raw in samples:
            document = self.documents[service]
            schema = expand(document["components"]["schemas"][name], document)
            Draft202012Validator(schema, format_checker=FormatChecker()).validate(json.loads(raw))

    def test_orders_page_validates_each_order_item(self):
        document = self.documents["orders"]
        schema = expand(document["components"]["schemas"]["OrderListResponse"], document)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        validator.validate({"items": [], "has_more": False, "next_cursor": None})
        with self.assertRaises(ValidationError):
            validator.validate({"items": [{}], "has_more": False, "next_cursor": None})

    def test_invalid_identity_examples_are_rejected(self):
        schema = expand(self.documents["inventory"]["components"]["schemas"]["CreateStock"], self.documents["inventory"])
        for value in (0, -1, 2147483648, "1001", True):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Draft202012Validator(schema).validate({"product_id": value, "warehouse_id": 1, "quantity": 0})

    def test_python_handlers_and_serializers_without_database(self):
        # Actual middleware/routers/serializers; no successful business transaction is claimed.
        common = '''
import json, socket, sys, os, secrets
os.environ["AQUASAVE_JWT_SECRET"]=secrets.token_urlsafe(48)
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
def forbidden(*args, **kwargs): raise AssertionError("Unexpected database/network access")
'''
        cases = {
            "payments": '''
from payments.main import create_app
from payments.config import Settings
from payments.schemas.payment import PaymentResponse
from fastapi.testclient import TestClient
with patch("payments.main.create_pool", forbidden), patch("psycopg.connect",forbidden):
 c=TestClient(create_app(Settings(password="offline-test-placeholder")))
 from aquasave_runtime import bearer
 c.headers["authorization"]=bearer("test",["admin"])
 for path in ["0","-1","abc","2147483648"]:
  r=c.get("/v1/payments/"+path); assert r.status_code==422
 r=c.post("/v1/payments",json={}); assert r.status_code==422
 assert r.headers["content-type"].startswith("application/problem+json")
 assert r.json()["type"]=="about:blank" and r.json()["errors"]
 for bad in [True,"900",1.0,0,2147483648]:
  r=c.post("/v1/payments",json={"order_id":bad,"amount_cents":790,"currency":"EUR"},headers={"Idempotency-Key":"offline-test"})
  assert r.status_code==422
 assert c.put("/v1/payments").status_code==405
 r=c.get("/absent"); assert r.status_code==404
 r=PaymentResponse.model_validate_json('{"id":42,"order_id":900,"amount_cents":20001,"currency":"EUR","status":"failed","created_at":"2026-12-12T12:00:00Z"}')
 assert r.model_dump(mode="json")["decline_reason"]=="amount_exceeds_limit"
 c.close()
''',
            "orders": '''
import os
os.environ["DJANGO_SETTINGS_MODULE"]="orders.settings"
import django
django.setup()
from django.test import Client
from orders.schemas.order import OrderResponse
with patch("orders.clients.runtime.get_runtime",forbidden),patch("orders.routers.order.get_runtime",forbidden),patch("psycopg.connect",forbidden):
 from aquasave_runtime import bearer
 c=Client(HTTP_AUTHORIZATION=bearer("test",["admin"]))
 assert c.get("/v1/orders?limit=0").status_code==422
 assert c.get("/v1/orders?cursor=unknown").status_code==422
 assert c.get("/v1/orders?cursor=0").status_code==422
 r=c.put("/v1/orders")
 assert r.status_code==405 and r["Allow"]=="GET, POST"
 assert c.get("/v1/orders/2147483648").status_code==422
 assert c.post("/v1/orders",data="{}",content_type="text/plain").status_code==415
 r=c.post("/v1/orders",data="{}",content_type="application/json")
 assert r.status_code==422 and r.json()["type"]=="about:blank"
 for bad in [True,"1001",1.0,0,2147483648]:
  body={"customer_id":1,"product_id":bad,"warehouse_id":1,"quantity":2,"unit_price_cents":790,"currency":"EUR"}
  assert c.post("/v1/orders",data=json.dumps(body),content_type="application/json",headers={"Idempotency-Key":"offline-test"}).status_code==422
 assert c.post("/v1/orders",data='{"padding":"'+ "x"*17000+'"}',content_type="application/json",headers={"Idempotency-Key":"offline-test"}).status_code==413
 r=OrderResponse.model_validate_json('{"order_id":900,"created_at":"2026-12-12T12:00:00Z","status":"paid","stage":"confirmed","total_cents":1580,"currency":"EUR","reservation_id":"12345678-1234-4234-8234-123456789012","payment_id":42,"retryable":false}')
 assert r.model_dump(mode="json")["payment_id"]==42
'''}
        for service, case in cases.items():
            result = subprocess.run([str(export.service_python(service)), "-I", "-B", "-c", common + case,
                                     str(export.service_folder(service))], capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, service + ": " + result.stderr.decode(errors="replace"))


    def test_authorize_role_and_subject_matrix(self):
        case = '''
import os,sys,time,jwt
from pathlib import Path
os.environ["AQUASAVE_JWT_SECRET"]="x"*48
sys.path.insert(0,sys.argv[1])
from aquasave_runtime import authorize,bearer,ISSUER,AUDIENCE
def token(subject,roles,**over):
    now=int(time.time())
    claims=dict(iss=ISSUER,aud=AUDIENCE,sub=subject,roles=roles,iat=now,exp=now+600)
    claims.update(over)
    return "Bearer "+jwt.encode(claims,"x"*48,algorithm="HS256")
def orders(subject,roles,method="GET",**over):
    return authorize([token(subject,roles,**over)],"orders",method)
assert orders("u",["admin"]) is None and orders("u",["admin"],"POST") is None
for role in (["analyst"],["logistics"]):
    assert orders("u",role) is None and orders("u",role,"POST")==403
for role in (["catalog_manager"],["customer"]):
    assert orders("u",role)==403 and orders("u",role,"POST")==403
assert orders("orders",["service_account"])==403
assert orders("orders",["service_account"],"POST")==403
assert authorize([token("orders",["service_account"])],"payments","POST") is None
assert authorize([token("dashboard",["service_account"])],"orders","GET")==403
assert authorize([token("dashboard",["service_account"])],"payments","POST")==403
assert authorize([token("random-service",["service_account"])],"orders","GET")==403
for legacy in (["order_operator"],["payment_operator"],["logistics_operator"],["orders_service"],["viewer"],["data_service"]):
    assert orders("u",legacy)==401
assert orders("u",[])==401
assert orders("u",["customer","admin"])==403
assert orders("u",["admin","invalid"])==401
assert orders("u",["analyst","admin"]) is None
for sub in ("orders","dashboard"):
    assert orders(sub,["admin"])==403
    assert authorize([token(sub,["admin","service_account"])],"payments","POST")==403
    assert authorize([token(sub,["service_account"])],"payments","GET")==403
assert orders("u",["admin"],iss="wrong")==401
assert orders("u",["admin"],aud="wrong")==401
now=int(time.time())
assert authorize(["Bearer "+jwt.encode(dict(iss=ISSUER,aud=AUDIENCE,sub="u",roles=["admin"],iat=now-700,exp=now-1),"x"*48,algorithm="HS256")],"orders","GET")==401
assert authorize(["Bearer "+jwt.encode(dict(iss=ISSUER,aud=AUDIENCE,sub="u",roles=["admin"],iat=now,exp=now+600),"y"*48,algorithm="HS256")],"orders","GET")==401
assert authorize(["Bearer "+jwt.encode(dict(iss=ISSUER,aud=AUDIENCE,sub="u",iat=now,exp=now+600),"x"*48,algorithm="HS256")],"orders","GET")==401
assert authorize(["Bearer "+jwt.encode(dict(iss=ISSUER,aud=AUDIENCE,sub="u",role="admin",roles="admin",iat=now,exp=now+600),"x"*48,algorithm="HS256")],"orders","GET")==401
assert authorize([],"orders","GET")==401
claims=jwt.decode(bearer("u",["admin"]).removeprefix("Bearer "),options=dict(verify_signature=False))
assert claims["roles"]==["admin"] and "role" not in claims
'''
        result = subprocess.run([str(export.service_python("payments")), "-I", "-B", "-c", case,
                                 str(export.service_folder("payments"))], capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))


if __name__ == "__main__":
    unittest.main()
