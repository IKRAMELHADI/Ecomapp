import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = json.loads((ROOT / "grafana/data-pipeline.json").read_text(encoding="utf-8"))
SUFFIXES = ("_total", "_bucket", "_count", "_sum")
# Déclarées hors de l'image data : l'API Dashboard (data/api, image à part) et Catalog (Ikram).
ELSEWHERE = {"aquasave_kpi_age_seconds", "aquasave_http_request_duration_seconds", "aquasave_graphql_operations"}
# Jobs et source de données de la configuration d'observability/ (Ikram), où ce tableau est à reprendre.
OTHER_JOBS = {"catalog"}
DATASOURCE = "aquasave-prometheus"
ROLES = ("admin", "service_account", "logistics", "analyst", "catalog_manager")


def targets():
    for panel in DASHBOARD["panels"]:
        for target in panel.get("targets", []):
            yield panel["title"], target


def test_each_role_of_the_brief_has_two_indicators():
    panels = DASHBOARD["panels"]
    for role in ROLES:
        row = next(panel for panel in panels if panel["type"] == "row" and panel["title"].startswith(role))
        charts = [p for p in panels if p["type"] != "row" and p["gridPos"]["y"] == row["gridPos"]["y"] + 1]
        assert len(charts) == 2, role


def test_panels_are_unique_and_do_not_overlap():
    ids = [panel["id"] for panel in DASHBOARD["panels"]]
    assert len(ids) == len(set(ids))
    cells = set()
    for panel in DASHBOARD["panels"]:
        box = panel["gridPos"]
        area = {(x, y) for x in range(box["x"], box["x"] + box["w"]) for y in range(box["y"], box["y"] + box["h"])}
        assert not cells & area, panel["title"]
        assert box["x"] + box["w"] <= 24, panel["title"]
        cells |= area


@pytest.mark.parametrize("title, target", list(targets()))
def test_queries_use_declared_metrics_and_scraped_jobs(title, target):
    code = "\n".join(path.read_text(encoding="utf-8") for path in ROOT.glob("*.py"))
    for metric in re.findall(r"\baquasave_[a-z_]+", target["expr"]):
        base = next((metric[:-len(s)] for s in SUFFIXES if metric.endswith(s)), metric)
        assert base in ELSEWHERE or f'"{base}' in code, (title, metric)
    jobs = set(re.findall(r"job_name:\s*(\S+)", (ROOT / "prometheus/prometheus.yml").read_text(encoding="utf-8")))
    for found in re.findall(r'job=~?"([^"]+)"', target["expr"]):
        assert set(found.split("|")) <= jobs | OTHER_JOBS, (title, found)
    assert target["datasource"]["uid"] == DATASOURCE
