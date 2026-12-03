"""Second lock inside Postgres: Row-Level Security (RLS).

The first lock is the code (every query filters by org_id). This one sits in the database itself: during a
gym request the connection switches to the restricted role `gymos_app`, and every table that has an
`org_id` column only shows and accepts rows of that gym. So even a future query that forgets
`WHERE org_id = ...` returns nothing from another gym instead of leaking it.

- Only gym requests (those that go through get_tenant) run as `gymos_app`. Login, the member app, public
  QR pages, webhooks, the Manima console and the hourly job use the normal role, because they
  legitimately span gyms; they keep relying on the code checks and the isolation tests.
- Both the role switch and the gym number are SET LOCAL: they end with the transaction, so a pooled
  connection can never carry one gym's setting into another request.
- If the database user isn't allowed to create or use the role (some hosted databases), RLS stays off,
  the app works as before, and the admin integrations page says so.
"""
import logging

from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

log = logging.getLogger("gymos.rls")
ROLE = "gymos_app"
POLICY = "tenant_isolation"
_available: bool | None = None


def tenant_tables(conn: Connection) -> list[str]:
    insp = inspect(conn)
    return sorted(t for t in insp.get_table_names() if any(c["name"] == "org_id" for c in insp.get_columns(t)))


def install(conn: Connection) -> list[str]:
    """Create the role, grants and one policy per tenant table. Safe to run again (new tables get covered)."""
    conn.execute(text(f"""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
            CREATE ROLE {ROLE} NOLOGIN NOSUPERUSER NOINHERIT NOBYPASSRLS;
          END IF;
        END $$;"""))
    conn.execute(text(f"GRANT {ROLE} TO CURRENT_USER"))
    conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {ROLE}"))
    conn.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ROLE}"))
    conn.execute(text(f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {ROLE}"))
    conn.execute(text(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {ROLE}"))
    conn.execute(text(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {ROLE}"))
    tables = tenant_tables(conn)
    for t in tables:
        conn.execute(text(f'ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY'))
        conn.execute(text(f'DROP POLICY IF EXISTS {POLICY} ON "{t}"'))
        conn.execute(text(
            f'CREATE POLICY {POLICY} ON "{t}" TO {ROLE} '
            f"USING (org_id = NULLIF(current_setting('app.org_id', true), '')::int) "
            f"WITH CHECK (org_id = NULLIF(current_setting('app.org_id', true), '')::int)"))
    return tables


def uninstall(conn: Connection) -> None:
    for t in tenant_tables(conn):
        conn.execute(text(f'DROP POLICY IF EXISTS {POLICY} ON "{t}"'))
        conn.execute(text(f'ALTER TABLE "{t}" DISABLE ROW LEVEL SECURITY'))


def available(conn: Connection) -> bool:
    """Can this database user switch to the restricted role? Checked once per process."""
    global _available
    if _available is None:
        try:
            _available = bool(conn.execute(text(
                f"SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') "
                f"AND pg_has_role(current_user, '{ROLE}', 'MEMBER')")).scalar())
        except Exception:  # noqa: BLE001
            _available = False
        if not _available:
            log.warning("Row-Level Security is OFF: role %s is missing or not granted (run alembic upgrade head)", ROLE)
    return _available


def _apply(conn: Connection, org_id: int) -> None:
    conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(int(org_id))})
    if available(conn):
        conn.execute(text(f"SET LOCAL ROLE {ROLE}"))


def enter_tenant(db: Session, org_id: int) -> None:
    """From now on this request's session only sees this gym's rows (every transaction, after commits too)."""
    db.info["rls_org_id"] = org_id
    _apply(db.connection(), org_id)


@event.listens_for(Session, "after_begin")
def _reapply(session: Session, transaction, connection: Connection) -> None:
    org_id = session.info.get("rls_org_id")
    if org_id is not None:
        _apply(connection, org_id)
