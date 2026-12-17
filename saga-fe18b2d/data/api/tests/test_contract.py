from pathlib import Path

import yaml

from app.main import app
from app.schemas.dashboard import (Alert, AlertList, AlertSources, HourPoint, LowStockLine, ServiceHealth, ServiceList,
                                   Sources, StockSource, Summary, TableSource, WarehouseFill, WarehouseList)
from app.schemas.recommendations import Recommendation, RecommendationList

CONTRACT = yaml.safe_load((Path(__file__).parents[1] / "openapi.yaml").read_text(encoding="utf-8"))
# Routes ouvertes : lues sans jeton, comme le catalogue.
OPEN = {"/v1/recommendations"}


def test_contract_and_models_have_the_same_fields():
    schemas = CONTRACT["components"]["schemas"]
    for model in (Summary, HourPoint, Sources, TableSource, StockSource, LowStockLine, Alert, AlertList, AlertSources,
                  WarehouseFill, WarehouseList, ServiceHealth, ServiceList, Recommendation, RecommendationList):
        assert set(schemas[model.__name__]["properties"]) == set(model.model_fields), model.__name__
        assert set(schemas[model.__name__]["required"]) == set(model.model_fields), model.__name__


def test_contract_routes_exist_and_are_secured():
    served = {route.path for route in app.routes}
    for path, methods in CONTRACT["paths"].items():
        assert path in served
        for operation in methods.values():
            if path in OPEN:
                # Sans jeton, ou avec un jeton valide ; aucun rôle exigé, donc pas de 403.
                assert operation["security"] == [{}, {"bearerAuth": []}]
                assert {"200", "401"} <= set(operation["responses"]) and "403" not in operation["responses"]
            else:
                assert operation["security"] == [{"bearerAuth": []}]
                assert {"200", "401", "403"} <= set(operation["responses"])


def test_every_error_of_the_contract_uses_the_common_format():
    problem = CONTRACT["components"]["schemas"]["Problem"]
    assert set(problem["required"]) == set(problem["properties"]) == {"type", "title", "status", "detail", "instance"}
    for methods in CONTRACT["paths"].values():
        for operation in methods.values():
            for status, response in operation["responses"].items():
                if status != "200":
                    assert response["content"] == {"application/problem+json": {
                        "schema": {"$ref": "#/components/schemas/Problem"}}}, status


def bounds(param):
    schema = param["schema"]
    found = {"required": param.get("required", False)}
    for part in schema.get("anyOf", [schema]):
        found.update({k: part[k] for k in ("minimum", "maximum") if k in part})
    if schema.get("default") is not None:
        found["default"] = schema["default"]
    return found


def test_contract_parameters_match_the_served_ones():
    served = app.openapi()["paths"]
    for path, methods in CONTRACT["paths"].items():
        for verb, operation in methods.items():
            params = {p["name"]: p for p in served[path][verb].get("parameters", [])}
            for param in operation.get("parameters", []):
                assert bounds(param) == bounds(params[param["name"]]), (path, param["name"])
