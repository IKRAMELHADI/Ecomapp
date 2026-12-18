from uuid import UUID
from typing import Annotated, Optional

from fastapi import APIRouter, Header, Path, Request, Response

from payments.schemas.payment import CreatePaymentRequest, PaymentResponse, ProblemResponse
from payments.services.payment import PaymentService

router = APIRouter(prefix="/v1/payments", tags=["Payments"])
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=200, pattern=r"^[!-~]{1,200}$")]


def error_response(description):
    return {"description": description,
            "content": {"application/problem+json": {"schema": ProblemResponse.model_json_schema()}}}


@router.post("", response_model=PaymentResponse, status_code=201,
             responses={200: {"model": PaymentResponse, "description": "Demande rejouée"},
                         409: error_response("Clé incompatible ou commande déjà payée"),
                         422: error_response("Corps ou clé absent ou invalide"),
                         503: error_response("Accès PostgreSQL indisponible"),
                         500: error_response("Erreur interne")},
              description="Paiement EUR accepté jusqu'à 20000 centimes inclus, refusé au-dessus, y compris avec demo_token=demo_card_accepted. demo_token=demo_card_declined est toujours refusé. "
                          "Un refus métier est enregistré et renvoyé en 201 avec status=failed. "
                          "La même clé et les mêmes champs renvoient le paiement existant en 200.")
def create_payment(body: CreatePaymentRequest, response: Response, request: Request, idempotency_key: Key,
                   correlation_id: Optional[str] = Header(None, alias="X-Correlation-ID")):
    payment, created = PaymentService(request.app.state.pool).create(body, idempotency_key, correlation_id)
    response.status_code = 201 if created else 200
    return payment


@router.get("/{payment_id}", response_model=PaymentResponse,
            responses={404: error_response("Paiement introuvable"),
                       422: error_response("Identifiant invalide"),
                       503: error_response("Accès PostgreSQL indisponible"),
                       500: error_response("Erreur interne")})
def get_payment(payment_id: Annotated[int, Path(gt=0, le=2147483647)], request: Request):
    return PaymentService(request.app.state.pool).get(payment_id)


@router.post("/{payment_id}/refund", response_model=PaymentResponse)
def refund(payment_id: Annotated[int, Path(gt=0, le=2147483647)], request: Request,
           idempotency_key: Key, correlation_id: Annotated[UUID, Header(alias="X-Correlation-ID")]):
    return PaymentService(request.app.state.pool).refund(payment_id, correlation_id)
