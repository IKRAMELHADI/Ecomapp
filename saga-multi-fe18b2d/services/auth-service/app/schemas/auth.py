from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Username = Field(pattern=r"^[a-z0-9][a-z0-9_.-]{2,63}$")
Role = Literal["admin", "catalog_manager", "analyst", "logistics", "service_account", "customer"]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256, repr=False)


class Refresh(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(min_length=20, max_length=200, repr=False)


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    role: Role


class Profile(BaseModel):
    username: str
    role: Role
    customer_id: int | None = None


class NewUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Username
    password: str = Field(min_length=12, max_length=256, repr=False)
    role: Literal["admin", "catalog_manager", "analyst", "logistics"]


class NewCustomer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Username
    password: str = Field(min_length=12, max_length=256, repr=False)
    customer_id: int = Field(ge=1, le=2147483647)


class RoleAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Username
    role: Literal["admin", "catalog_manager", "analyst", "logistics"]


class User(BaseModel):
    username: str
    role: Role
    customer_id: int | None = None
