import threading

import pyarrow as pa
import pyarrow.compute as pc
from deltalake import DeltaTable

from app.core import config

_tables = {}
_lock = threading.Lock()


def _table(uri):
    # Gardée en mémoire : seul le journal des versions ajoutées depuis l'appel précédent est relu.
    dt = _tables.get(uri)
    if dt is None:
        dt = _tables[uri] = DeltaTable(uri, storage_options=config.storage_options(uri))
    else:
        dt.update_incremental()
    return dt


def _since(data, column, start):
    return pc.field(column) >= pa.scalar(start, data.schema.field(column).type)


def _last_update(data):
    return pc.max(data.to_table(columns=["updated_at"])["updated_at"]).as_py()


def minute_windows(uri, start, end):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        window = _since(data, "window_start", start) & ~_since(data, "window_start", end)
        rows = data.to_table(columns=["window_start", "orders", "revenue_cents"], filter=window)
        # Une ligne par mise à jour d'une minute : sa valeur courante est le maximum (elle ne fait que croître).
        current = rows.group_by("window_start").aggregate([("orders", "max"), ("revenue_cents", "max")])
        current = current.select(["window_start", "orders_max", "revenue_cents_max"]).rename_columns(
            ["window_start", "orders", "revenue_cents"]
        )
        return current.to_pylist(), _last_update(data), dt.version()


def last_update(uri):
    with _lock:
        return _last_update(_table(uri).to_pyarrow_dataset())


def recent_alerts(uri, since, limit):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        rows = data.to_table(filter=_since(data, "window_start", since)).sort_by([("window_start", "descending")])
        return rows.slice(0, limit).to_pylist(), _last_update(data), dt.version()


def _current_alerts(rows, value, worse):
    # Une ligne par mise à jour d'une alerte : sa valeur courante est la pire enregistrée (la valeur d'une minute ne
    # fait qu'empirer), détectée à la première écriture.
    alerts = {}
    for r in rows:
        a = alerts.get(r["alert_id"])
        if a is None:
            alerts[r["alert_id"]] = {**r, "detected_at": r["updated_at"]}
            continue
        first, last = min(a["detected_at"], r["updated_at"]), max(a["updated_at"], r["updated_at"])
        if worse(r[value], a[value]):
            a.update(r)
        a["detected_at"], a["updated_at"] = first, last
    return sorted(alerts.values(), key=lambda a: (a["window_start"], a["alert_id"]), reverse=True)


def stock_alerts(uri, since, limit):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        rows = data.to_table(filter=_since(data, "window_start", since)).to_pylist()
        # Disponible minimal de la minute.
        recent = _current_alerts(rows, "value", lambda new, old: new < old)
        return recent[:limit], _last_update(data), dt.version()


def warehouse_alerts(uri, since, limit):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        rows = data.to_table(filter=_since(data, "window_start", since) & pc.field("alert_id").is_valid()).to_pylist()
        # Pic du remplissage de la minute.
        recent = _current_alerts(rows, "peak_fill_pct", lambda new, old: new > old)
        return recent[:limit], _last_update(data), dt.version()


def payment_failures(uri, since, limit):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        rows = data.to_table(filter=_since(data, "window_start", since)).to_pylist()
        # Une ligne par refus, jamais mise à jour : un même refus écrit deux fois garde une seule alerte.
        recent = _current_alerts(rows, "value", lambda new, old: False)
        return recent[:limit], _last_update(data), dt.version()


def payment_peaks(uri, since, limit):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        rows = data.to_table(filter=_since(data, "window_start", since) & pc.field("alert_id").is_valid()).to_pylist()
        # Refus de la minute : ils ne font que croître.
        recent = _current_alerts(rows, "failures", lambda new, old: new > old)
        return recent[:limit], _last_update(data), dt.version()


def cart_alerts(uri, since, limit):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        rows = data.to_table(filter=_since(data, "window_start", since) & pc.field("alert_id").is_valid()).to_pylist()
        # Une ligne par session close, jamais mise à jour : une session écrite deux fois garde une seule alerte.
        recent = _current_alerts(rows, "cart_total_cents", lambda new, old: False)
        return recent[:limit], _last_update(data), dt.version()


def closed_sessions(uri, start, end):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        # Une session compte le jour où elle se clôt, 30 min après son dernier événement de panier.
        day = _since(data, "window_end", start) & ~_since(data, "window_end", end)
        rows = data.to_table(columns=["session_id", "window_start", "alert_id"], filter=day)
        sessions = rows.group_by(["session_id", "window_start"]).aggregate([("alert_id", "count")])
        abandoned = pc.sum(pc.greater(sessions["alert_id_count"], 0)).as_py() or 0
        return sessions.num_rows, abandoned, _last_update(data), dt.version()


def warehouse_states(uri):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        rows = data.to_table(columns=["warehouse_id", "stock_quantity", "capacity_units", "last_event_at", "updated_at"])
        # Dernier état de chaque entrepôt : la ligne du dernier événement, quelle que soit sa minute. Le regroupement
        # se fait dans Arrow pour ne convertir en Python qu'une poignée de lignes.
        latest = rows.group_by("warehouse_id").aggregate([("last_event_at", "max")])
        latest = latest.select(["warehouse_id", "last_event_at_max"]).rename_columns(["warehouse_id", "last_event_at"])
        candidates = rows.join(latest, keys=["warehouse_id", "last_event_at"], join_type="inner").to_pylist()
        states = {}
        for r in candidates:
            # Plusieurs versions d'une même minute peuvent porter le même dernier événement : même état.
            if r["warehouse_id"] not in states or r["updated_at"] > states[r["warehouse_id"]]["updated_at"]:
                states[r["warehouse_id"]] = r
        return list(states.values()), _last_update(data), dt.version()


def recommendations(reco_uri, features_uri, catalog_uri, product_id):
    with _lock:
        reco = _table(reco_uri)
        data = reco.to_pyarrow_dataset()
        as_of = pc.max(data.to_table(columns=["as_of"])["as_of"])
        latest = pc.field("as_of") == as_of
        rows = data.to_table(filter=latest & (pc.field("product_id") == product_id)) if product_id else None
        fallback = rows is None or rows.num_rows == 0
        if fallback:
            rows = data.to_table(filter=latest & pc.field("product_id").is_null())
        ids = pc.field("product_id").isin(rows["recommended_id"].to_pylist())
        found = _table(features_uri).to_pyarrow_dataset().to_table(filter=latest & ids)
        active = _table(catalog_uri).to_pyarrow_dataset().to_table(
            columns=["product_id"], filter=(pc.field("status") == "active") & ids)
        return {
            "as_of": as_of.as_py(),
            "fallback": fallback,
            "rows": rows.sort_by("rank").to_pylist(),
            "features": found.to_pylist(),
            "active": set(active["product_id"].to_pylist()),
            "last": pc.max(data.to_table(columns=["computed_at"])["computed_at"]).as_py(),
            "version": reco.version(),
        }
