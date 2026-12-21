from sqlalchemy import create_engine, text

from src.config import DATABASE_URL


def get_engine():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set - add it to .env (local) or the environment (Docker/CI)")
    return create_engine(DATABASE_URL)


if __name__ == "__main__":
    with get_engine().connect() as conn:
        rows = conn.execute(text(
            "SELECT schema_name FROM information_schema.schemata "
            "WHERE schema_name IN ('raw','clean','features') ORDER BY 1"
        )).fetchall()
    print("Connected. Schemas:", [r[0] for r in rows])