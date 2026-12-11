from contextlib import contextmanager
import os
import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://pyj_app:PyJ_Concilia_2026!@127.0.0.1:5432/conciliacion_pyj",
)


def get_connection():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


@contextmanager
def scoped_db(user_id: int | None = None, role: str | None = None):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if user_id is not None:
                cur.execute("SELECT set_config('app.current_user_id', %s, true)", (str(user_id),))
            if role is not None:
                cur.execute("SELECT set_config('app.current_role', %s, true)", (str(role),))
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
