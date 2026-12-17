from fastapi import APIRouter, Depends, Request, Response

from app.schemas.auth import Login, NewCustomer, NewUser, Profile, Refresh, RoleAssignment, Tokens, User
from app.security import tokens
from app.services import auth

router = APIRouter()
NO_STORE = {"Cache-Control": "no-store"}


@router.post("/v1/auth/login", response_model=Tokens)
def login(body: Login, response: Response):
    response.headers.update(NO_STORE)
    return auth.login(body.username, body.password)


@router.post("/v1/auth/refresh", response_model=Tokens)
def refresh(body: Refresh, response: Response):
    response.headers.update(NO_STORE)
    return auth.refresh(body.refresh_token)


@router.post("/v1/auth/logout", status_code=204)
def logout(body: Refresh):
    auth.logout(body.refresh_token)


@router.get("/v1/auth/me", response_model=Profile)
def me(request: Request):
    claims = tokens.claims(request)
    return {"username": claims["sub"], "role": claims["roles"][0], "customer_id": claims.get("customer_id")}


@router.post("/v1/admin/users", response_model=User, status_code=201)
def create_user(body: NewUser, _admin=Depends(tokens.require_admin)):
    return auth.create_user(body.username, body.password, body.role)


@router.post("/v1/admin/roles", response_model=User)
def assign_role(body: RoleAssignment, _admin=Depends(tokens.require_admin)):
    return auth.assign_role(body.username, body.role)


# Appelée par Commandes à l'inscription d'un client, avec son jeton de service.
@router.post("/v1/internal/customers", response_model=User, status_code=201)
def create_customer(body: NewCustomer, _service=Depends(tokens.require_provisioner)):
    return auth.create_user(body.username, body.password, "customer", body.customer_id)
