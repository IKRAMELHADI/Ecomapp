import os
from orders.schemas.order import CartRequest, CommercialStock, Timeline
from orders.services.cart import summary, visible, lines_of
from uuid import UUID
import hashlib
import json
import logging
import re
from functools import wraps
from django.http import JsonResponse
from django.core.exceptions import RequestDataTooBig
from django.views.decorators.csrf import csrf_exempt
from pydantic import ValidationError
from psycopg import Error, OperationalError, InterfaceError
from psycopg.errors import InsufficientPrivilege, UndefinedColumn, UndefinedTable
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests

from orders.clients.runtime import get_runtime
from orders.schemas.order import PaymentChoice, CreateOrderRequest, OrderResponse, OrderListParams, OrderListResponse, OrderListItem, CustomerRegistration, CustomerCreated, OrderStatusUpdate
from orders.repositories.order import OrderRepository
from orders.services.checkout import CheckoutService
from orders.services.errors import DependencyUnavailable, OrderError
from aquasave_runtime import subject_of

logger = logging.getLogger(__name__)


def problem(request,status,detail,**extra):
    response = JsonResponse({"type":"about:blank","title":"Erreur de commande","status":status,
                             "detail":detail,"instance":request.path,**extra},status=status,content_type="application/problem+json")
    if status==503:
        response["Retry-After"]="1"
    return response


def refuse(request,detail):
    logging.getLogger("aquasave.auth").warning("access_denied service=orders sub=%s method=%s path=%s status=403",
                                               subject_of([request.headers.get("Authorization","")]),request.method,request.path)
    return problem(request,403,detail)


def errors(view):
    @wraps(view)
    def wrapped(request,*args,**kwargs):
        try:
            return view(request,*args,**kwargs)
        except OrderError as error:
            if error.status==403:
                return refuse(request,str(error))
            return problem(request,error.status,str(error),**error.extra)
        except (ValidationError,json.JSONDecodeError,UnicodeDecodeError) as error:
            return problem(request,422,"Corps ou paramètres invalides.")
        except RequestDataTooBig:
            return problem(request,413,"Le corps de la demande dépasse 16 Kio.")
        except (OperationalError,InterfaceError,PoolClosed,PoolTimeout,TooManyRequests,
                InsufficientPrivilege,UndefinedColumn,UndefinedTable):
            return problem(request,503,"Accès PostgreSQL temporairement indisponible.",retryable=True)
        except Exception as error:
            import traceback
            logger.error("Orders internal error (%s): %s",type(error).__name__, traceback.format_exc())
            return problem(request,500,"La demande n'a pas pu être traitée.")
    return wrapped


def method_error(request,allowed):
    response=problem(request,405,"Méthode indisponible.")
    response["Allow"]=allowed
    return response


def order_json(request, result):
    if getattr(request,"auth_customer_id",None) is not None:
        # Legacy consumers still expect these top-level fields, never their internal values.
        result=result.model_copy(update={"reservation_id":None,"allocation_strategy":None,"payment_id":None})
    return result.model_dump(mode="json")


@errors
def create_order(request):
    if request.content_type!="application/json":
        return problem(request,415,"Un corps application/json est requis.")
    key=request.headers.get("Idempotency-Key","")
    if not re.fullmatch(r"[!-~]{1,200}",key):
        return problem(request,422,"Idempotency-Key est requis (1 à 200 caractères ASCII sans espace).")
    raw=json.loads(request.body)
    schema=CartRequest if isinstance(raw,dict) and "items" in raw else CreateOrderRequest
    body=schema.model_validate_json(request.body).model_dump()
    customer_id = getattr(request, "auth_customer_id", None)
    if customer_id is not None:
        # Le client est celui du jeton : customer_id peut être omis, mais jamais désigner un autre client.
        if body["customer_id"] is None:
            body["customer_id"] = customer_id
        elif body["customer_id"] != customer_id:
            return refuse(request,"Le client doit correspondre au compte connecté.")
        if body.get("warehouse_id") is not None:
            return refuse(request,"L’entrepôt est attribué automatiquement pour un compte client.")
        key = "customer:" + hashlib.sha256(f"{customer_id}:{key}".encode()).hexdigest()
    elif body["customer_id"] is None:
        return problem(request,422,"customer_id est requis pour un compte interne.")
    deferred = request.headers.get("X-Checkout-Mode") == "deferred"
    result,created=CheckoutService(get_runtime()).create(body,key,deferred)
    return JsonResponse(order_json(request,result),status=201 if created else 200)


@csrf_exempt
@errors
def action(request, order_id, operation):
    if request.method != "POST":
        return method_error(request,"POST")
    key = request.headers.get("Idempotency-Key", "")
    if not re.fullmatch(r"[!-~]{1,200}", key) or len(order_id)>10 or not 0<int(order_id)<=2147483647:
        return problem(request,422,"Clé ou identifiant invalide.")
    if request.content_type != "application/json":
        return problem(request,415,"Corps JSON requis.")
    choice = PaymentChoice.model_validate_json(request.body).token if operation == "pay" else None
    if not choice and json.loads(request.body) != {}:
        return problem(request,422,"Corps vide attendu.")
    scoped = operation + ":" + hashlib.sha256(f"{order_id}:{key}".encode()).hexdigest()
    result = CheckoutService(get_runtime()).action(int(order_id), getattr(request,"auth_customer_id",None),
        scoped, choice, request.headers.get("X-Saga-Step") == "next")
    return JsonResponse(order_json(request,result))


@csrf_exempt
def collection(request):
    if request.method == "POST":
        return create_order(request)
    if request.method == "GET":
        return list_orders(request)
    return method_error(request, "GET, POST")


@errors
def get_order(request,order_id):
    if request.method!="GET":
        return method_error(request,"GET")
    if len(order_id)>10 or not order_id.isascii() or not order_id.isdecimal() or not 0<int(order_id)<=2147483647:
        return problem(request,422,"Identifiant invalide.")
    result=CheckoutService(get_runtime()).get(int(order_id), customer_id=getattr(request, "auth_customer_id", None))
    return JsonResponse(order_json(request,result))


@csrf_exempt
@errors
def change_status(request,order_id):
    if request.method!="POST":
        return method_error(request,"POST")
    if "admin" not in getattr(request,"auth_roles",()):
        return refuse(request,"Seul un administrateur fait avancer une commande.")
    if request.content_type!="application/json":
        return problem(request,415,"Un corps application/json est requis.")
    if len(order_id)>10 or not order_id.isascii() or not order_id.isdecimal() or not 0<int(order_id)<=2147483647:
        return problem(request,422,"Identifiant invalide.")
    status=OrderStatusUpdate.model_validate_json(request.body).status
    return JsonResponse(CheckoutService(get_runtime()).advance_status(int(order_id),status).model_dump(mode="json"))


@errors
def list_orders(request):
    if request.method!="GET":
        return method_error(request,"GET")
    try:
        params = OrderListParams(
            cursor=int(request.GET.get("cursor")) if "cursor" in request.GET else None,
            limit=int(request.GET.get("limit", 20)),
            status=request.GET.get("status"),
            customer_id=int(request.GET.get("customer_id")) if "customer_id" in request.GET else None,
        )
    except (ValueError, ValidationError):
        return problem(request,422,"Paramètres de pagination invalides.")
    customer_id = getattr(request, "auth_customer_id", None)
    if customer_id is not None and params.customer_id not in (None, customer_id):
        return refuse(request,"Le filtre client doit correspondre au compte connecté.")
    with get_runtime().pool.connection() as connection:
        items, next_cursor, has_more = OrderRepository(connection).list(
            cursor=params.cursor, limit=params.limit, status=params.status, customer_id=customer_id if customer_id is not None else params.customer_id
        )
    item_list = [OrderListItem(
        **summary(row["request"],row["stage"],row["status"],row["created_at"],row["updated_at"]),
        order_id=row["id"], customer_id=row["customer_id"], created_at=row["created_at"], status=row["status"],
        stage=row["stage"], total_cents=row["total_cents"], currency="EUR"
    ) for row in items]
    response = OrderListResponse(items=item_list, next_cursor=next_cursor, has_more=has_more)
    return JsonResponse(response.model_dump(mode="json"))


@errors
def availability(request, product_id):
    if request.method!="GET":
        return method_error(request,"GET")
    if len(product_id)>10 or not 0<int(product_id)<=2147483647:
        return problem(request,422,"Article invalide.")
    threshold=max(1,min(100,int(os.getenv("SHOP_LOW_STOCK_THRESHOLD","5"))))
    try:
        # Lu par l'API Stock : Orders n'a aucun droit sur le schéma inventory.
        available=get_runtime().inventory.available(int(product_id))
    except DependencyUnavailable:
        return problem(request,503,"Disponibilité momentanément inconnue.",retryable=True)
    data=CommercialStock(product_id=int(product_id),availability="out_of_stock" if not available else
        "low_stock" if available<=threshold else "in_stock",
        remaining_units=available if 0<available<=threshold else None)
    result=JsonResponse(data.model_dump(exclude_none=True))
    result["Cache-Control"]="no-store"
    return result


@errors
def timeline(request,order_id):
    if request.method!="GET":
        return method_error(request,"GET")
    if "admin" not in getattr(request,"auth_roles",()):
        return refuse(request,"Administration uniquement.")
    if len(order_id)>10 or not 0<int(order_id)<=2147483647:
        return problem(request,422,"Commande invalide.")
    with get_runtime().pool.connection() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        order=OrderRepository(conn).by_id(int(order_id))
        if not order:
            return problem(request,404,"Commande introuvable.")
        # Seule l'Outbox d'Orders est lue ; les étapes Stock et Paiement viennent des états des lignes.
        events=conn.execute("""SELECT 'Orders' AS service,event_id,event_type,event_time,published,published_at,attempts,
                                      payload->>'product_id' AS product_id,payload->>'status' AS status
                               FROM orders.outbox WHERE correlation_id=%s
                               ORDER BY event_time,event_id""",(order.correlation_id,)).fetchall()
        lines=[dict(visible(l),reservation_id=UUID(l["reservation_id"]) if l.get("reservation_id") else order.reservation_id,
                    allocation_strategy=l.get("allocation_strategy"))
               for l in lines_of(order.request,order.stage)]
        info=summary(order.request,order.stage,order.status,order.order_created_at,order.updated_at)
        result=Timeline(items=lines,events=events,correlation_id=order.correlation_id,
                        stage=order.stage,status=order.status,total_cents=order.total_cents,
                        interrupted_product_id=order.request.get("interrupted_product_id"),
                        payment_status=info["payment_status"])
    return JsonResponse(result.model_dump(mode="json"))


def not_found(request,exception=None):
    return problem(request,404,"Route introuvable.")


def server_error(request):
    return problem(request,500,"La demande n'a pas pu être traitée.")


def inline(model):
    doc=model.model_json_schema()
    definitions=doc.pop("$defs",{})
    def expand(node):
        if isinstance(node,list):
            return [expand(v) for v in node]
        if isinstance(node,dict):
            if "$ref" in node:
                return expand(definitions[node["$ref"].split("/")[-1]])
            return {k:expand(v) for k,v in node.items()}
        return node
    return expand(doc)


def openapi(request):
    errors={str(status):{"description":description} for status,description in (
        (409,"Clé incompatible ou stock refusé"),(422,"Données invalides"),(500,"Erreur interne"),(503,"Interruption rejouable"))}
    list_errors={str(status):{"description":description} for status,description in (
        (422,"Paramètres de pagination invalides"),(500,"Erreur interne"),(503,"Interruption rejouable"))}
    from api_contract import describe
    return JsonResponse(describe({"openapi":"3.1.0","info":{"title":"AquaSave Orders","version":"0.1.0"},
        "paths":{
            "/v1/availability/{product_id}":{"get":{"security":[],"x-required-scope":"public",
                "parameters":[{"in":"path","name":"product_id","required":True,"schema":{"type":"integer"}}],
                "responses":{"200":{"description":"Disponibilité commerciale lue auprès de Stock ; 503 si Stock ne répond pas","content":{"application/json":{"schema":inline(CommercialStock)}}},**errors}}},
            "/v1/orders/{order_id}/timeline":{"get":{"x-required-scope":"admin",
                "parameters":[{"in":"path","name":"order_id","required":True,"schema":{"type":"integer"}}],
                "responses":{"200":{"description":"Lignes, paiement et Outbox d'Orders","content":{"application/json":{"schema":inline(Timeline)}}},**errors}}},
            "/v1/orders":{"post":{"summary":"Panier EUR multi-produits ou demande historique",
            "parameters":[{"in":"header","name":"Idempotency-Key","required":True,"schema":{"type":"string","pattern":"^[!-~]{1,200}$"}},{"in":"header","name":"X-Checkout-Mode","schema":{"type":"string","enum":["deferred"]}}],
            "requestBody":{"required":True,"content":{"application/json":{"schema":{"oneOf":[inline(CreateOrderRequest),inline(CartRequest)]}}}},
            "responses":{"201":{"description":"Commande créée. Lire status et stage, dont awaiting_payment en mode deferred","content":{"application/json":{"schema":inline(OrderResponse)}}},
                         "200":{"description":"Commande rejouée ou reprise"},**errors}},
            "get":{"summary":"Liste paginée des commandes",
            "parameters":[
                {"in":"query","name":"cursor","schema":{"type":"integer","minimum":1},"description":"Curseur exclusif (order_id)"},
                {"in":"query","name":"limit","schema":{"type":"integer","minimum":1,"maximum":100,"default":20},"description":"Limite par page"},
                {"in":"query","name":"status","schema":{"type":"string","enum":OrderListParams.model_json_schema()["properties"]["status"]["anyOf"][0]["enum"]},"description":"Filtrer par statut"},
                {"in":"query","name":"customer_id","schema":{"type":"integer","minimum":1},"description":"Filtrer par client"}
            ],
            "responses":{"200":{"description":"Liste paginée des commandes","content":{"application/json":{"schema":OrderListResponse.model_json_schema()}}},**list_errors}}},
            "/v1/customers":{"post":{"summary":"Inscription d'un client : fiche client dans orders, compte créé par Auth",
                "security":[],"x-required-scope":"public",
                "requestBody":{"required":True,"content":{"application/json":{"schema":CustomerRegistration.model_json_schema()}}},
                "responses":{"201":{"description":"Client et compte créés","content":{"application/json":{"schema":CustomerCreated.model_json_schema()}}},
                             "409":{"description":"Identifiant ou e-mail déjà utilisé"},"422":{"description":"Données invalides"},
                             "503":{"description":"Auth ou PostgreSQL indisponible, rien n'est enregistré"}}}},
            **{"/v1/orders/{order_id}/"+op:{"post":{
                "parameters":[{"in":"path","name":"order_id","required":True,"schema":{"type":"integer","minimum":1}},
                              {"in":"header","name":"Idempotency-Key","required":True,"schema":{"type":"string"}},
                              *([{"in":"header","name":"X-Saga-Step","schema":{"type":"string","enum":["next"]}}] if op=="cancel" else [])],
                "requestBody":{"required":True,"content":{"application/json":{"schema": PaymentChoice.model_json_schema() if op=="pay" else {"type":"object","additionalProperties":False}}}},
                "responses":{"200":{"description":"État durable de la Saga","content":{"application/json":{"schema":inline(OrderResponse)}}}, **errors}}}
                for op in ("pay","cancel")},
            "/v1/orders/{order_id}/status":{"post":{"summary":"Avancer une commande payée : en préparation, expédiée, livrée (admin)",
                "parameters":[{"in":"path","name":"order_id","required":True,"schema":{"type":"integer","minimum":1}}],
                "requestBody":{"required":True,"content":{"application/json":{"schema":OrderStatusUpdate.model_json_schema()}}},
                "responses":{"200":{"description":"Commande au nouveau statut, ou déjà à ce statut","content":{"application/json":{"schema":inline(OrderResponse)}}},
                             "403":{"description":"Rôle autre qu'admin"},"404":{"description":"Commande introuvable"},
                             "409":{"description":"Statut actuel incompatible (paid → preparing → shipped → delivered)"},
                             "422":{"description":"Données invalides"},"503":{"description":"Interruption rejouable"}}}},
            "/v1/orders/{order_id}":{"get":{"parameters":[{"in":"path","name":"order_id","required":True,"schema":{"type":"integer","minimum":1}}],
                "responses":{"200":{"description":"Avancement de la commande","content":{"application/json":{"schema":inline(OrderResponse)}}},"403":{"description":"Commande d'un autre client (compte customer)"},"404":{"description":"Commande introuvable"},**errors}}}}}, "orders"))
