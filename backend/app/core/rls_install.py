"""Install or refresh row-level security policies: `python -m app.core.rls_install`.
Run after adding a new table with org_id (later migrations should call rls.install too)."""
from app.core import rls
from app.core.db import engine

if __name__ == "__main__":
    with engine.begin() as conn:
        tables = rls.install(conn)
    print(f"Row-level security on {len(tables)} tables: {', '.join(tables)}")
