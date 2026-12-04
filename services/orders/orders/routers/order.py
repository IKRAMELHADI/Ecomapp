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
from orders.schemas.order import CreateOrderRequest, OrderResponse
from orders.services.checkout import CheckoutService
from orders.services.errors import OrderError

logger = logging.getLogger(__name__)


def problem(request,status,detail,**extra):
    response = JsonResponse({"type":"about:blank","title":"Erreur de commande","status":status,
                             "detail":detail,"instance":request.path,**extra},status=status,content_type="application/problem+json")
    if status==503:
        response["Retry-After"]="1"
    return response


def errors(view):
    @wraps(view)
    def wrapped(request,*args,**kwargs):
        try:
            return view(request,*args,**kwargs)
        except OrderError as error:
            return problem(request,error.status,str(error),**error.extra)
        except (ValidationError,json.JSONDecodeError,UnicodeDecodeError) as error:
            return problem(request,422,"Corps ou paramètres invalides.")
        except RequestDataTooBig:
            return problem(request,413,"Le corps de la demande dépasse 16 Kio.")
        except (OperationalError,InterfaceError,PoolClosed,PoolTimeout,TooManyRequests,
                InsufficientPrivilege,UndefinedColumn,UndefinedTable):
            return problem(request,503,"Accès PostgreSQL temporairement indisponible.",retryable=True)
        except Exception as error:
            logger.error("Orders internal error (%s)",type(error).__name__)
            return problem(request,500,"La demande n'a pas pu être traitée.")
    return wrapped


def method_error(request,allowed):
    response=problem(request,405,"Méthode indisponible.")
    response["Allow"]=allowed
    return response


@csrf_exempt
@errors
def create_order(request):
    if request.method!="POST":
        return method_error(request,"POST")
    if request.content_type!="application/json":
        return problem(request,415,"Un corps application/json est requis.")
    key=request.headers.get("Idempotency-Key","")
    if not re.fullmatch(r"[!-~]{1,200}",key):
        return problem(request,422,"Idempotency-Key est requis (1 à 200 caractères ASCII sans espace).")
    body=CreateOrderRequest.model_validate_json(request.body).model_dump()
    result,created=CheckoutService(get_runtime()).create(body,key)
    return JsonResponse(result.model_dump(mode="json"),status=201 if created else 200)


@errors
def get_order(request,order_id):
    if request.method!="GET":
        return method_error(request,"GET")
    if len(order_id)>10 or not order_id.isascii() or not order_id.isdecimal() or not 0<int(order_id)<=2147483647:
        return problem(request,422,"Identifiant invalide.")
    return JsonResponse(CheckoutService(get_runtime()).get(int(order_id)).model_dump(mode="json"))


def not_found(request,exception=None):
    return problem(request,404,"Route introuvable.")


def server_error(request):
    return problem(request,500,"La demande n'a pas pu être traitée.")


def openapi(request):
    errors={str(status):{"description":description} for status,description in (
        (409,"Clé incompatible ou stock refusé"),(422,"Données invalides"),(500,"Erreur interne"),(503,"Interruption rejouable"))}
    return JsonResponse({"openapi":"3.1.0","info":{"title":"AquaSave Orders","version":"0.1.0"},
        "paths":{"/v1/orders":{"post":{"summary":"Commande EUR mono-produit ; prix de démonstration fourni par l'appelant",
            "parameters":[{"in":"header","name":"Idempotency-Key","required":True,"schema":{"type":"string","pattern":"^[!-~]{1,200}$"}}],
            "requestBody":{"required":True,"content":{"application/json":{"schema":CreateOrderRequest.model_json_schema()}}},
            "responses":{"201":{"description":"Commande créée, vérifier status paid ou payment_failed","content":{"application/json":{"schema":OrderResponse.model_json_schema()}}},
                         "200":{"description":"Commande rejouée ou reprise"},**errors}}},
            "/v1/orders/{order_id}":{"get":{"parameters":[{"in":"path","name":"order_id","required":True,"schema":{"type":"integer","minimum":1}}],
                "responses":{"200":{"description":"Avancement de la commande","content":{"application/json":{"schema":OrderResponse.model_json_schema()}}},"404":{"description":"Commande introuvable"},**errors}}}}})
