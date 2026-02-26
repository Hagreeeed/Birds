import psycopg2
from psycopg2.pool import SimpleConnectionPool
from app.core.config import get_settings

_pool: SimpleConnectionPool | None = None

def init_pool():
    global _pool
    settings = get_settings()
    _pool = SimpleConnectionPool(minconn=1, maxconn=10, dsn=settings.db_url)

def get_conn():
    if _pool is None:
        raise RuntimeError('Connection pool not initialized')
    return _pool.getconn()

def release_conn(conn):
    if _pool:
        _pool.putconn(conn)

def close_pool():
    if _pool:
        _pool.closeall()
