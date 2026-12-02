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


def minute_windows(uri, start, end):
    with _lock:
        dt = _table(uri)
        data = dt.to_pyarrow_dataset()
        ts = data.schema.field("window_start").type
        window = (pc.field("window_start") >= pa.scalar(start, ts)) & (pc.field("window_start") < pa.scalar(end, ts))
        rows = data.to_table(columns=["window_start", "orders", "revenue_cents"], filter=window).to_pylist()
        last = pc.max(data.to_table(columns=["updated_at"])["updated_at"]).as_py()
        return rows, last, dt.version()
