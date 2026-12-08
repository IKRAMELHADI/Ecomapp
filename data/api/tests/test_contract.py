from pathlib import Path

import yaml

from app.main import app
from app.schemas.dashboard import Alert, AlertList, HourPoint, Sources, StockSource, Summary, TableSource
from app.schemas.recommendations import Recommendation, RecommendationList

CONTRACT = yaml.safe_load((Path(__file__).parents[1] / "openapi.yaml").read_text(encoding="utf-8"))


def test_contract_and_models_have_the_same_fields():
    schemas = CONTRACT["components"]["schemas"]
    for model in (Summary, HourPoint, Sources, TableSource, StockSource, Alert, AlertList, Recommendation, RecommendationList):
        assert set(schemas[model.__name__]["properties"]) == set(model.model_fields), model.__name__
        assert set(schemas[model.__name__]["required"]) == set(model.model_fields), model.__name__


def test_contract_routes_exist_and_are_secured():
    served = {route.path for route in app.routes}
    for path, methods in CONTRACT["paths"].items():
        assert path in served
        for operation in methods.values():
            assert operation["security"] == [{"bearerAuth": []}]
            assert {"200", "401", "403"} <= set(operation["responses"])
