from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core import config

pool = None


def open_pool():
    global pool
    pool = ConnectionPool(open=True, min_size=1, max_size=5, timeout=3,
                          kwargs={**config.DB, "row_factory": dict_row, "connect_timeout": 3,
                                  "options": "-c statement_timeout=3000"})
    return pool


def close_pool():
    if pool is not None:
        pool.close()


def connection():
    return pool.connection()
