"""two-step login, sign out everywhere, row-level security

Revision ID: c7d8sec07
Revises: b5c6pos06
Create Date: 2026-12-03 20:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c7d8sec07"
down_revision: Union[str, Sequence[str], None] = "b5c6pos06"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("token_version", sa.Integer(), server_default="0", nullable=False))
    op.add_column("users", sa.Column("totp_secret_enc", sa.String(300)))
    op.add_column("users", sa.Column("totp_pending_enc", sa.String(300)))
    op.add_column("users", sa.Column("totp_enabled_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("totp_last_step", sa.BigInteger()))
    op.add_column("users", sa.Column("backup_codes", sa.JSON()))

    # Row-Level Security needs permission to create a role. On hosted databases that refuse it, skip with a
    # warning: the app keeps working on its code-level checks (and the admin page shows RLS as off).
    from app.core import rls
    conn = op.get_bind()
    conn.exec_driver_sql("SAVEPOINT rls_setup")
    try:
        rls.install(conn)
        conn.exec_driver_sql("RELEASE SAVEPOINT rls_setup")
    except Exception as e:  # noqa: BLE001
        conn.exec_driver_sql("ROLLBACK TO SAVEPOINT rls_setup")
        print(f"WARNING: row-level security not installed ({e.__class__.__name__}: {e}). "
              "Ask your database host for CREATEROLE, then run: python -m app.core.rls_install")


def downgrade() -> None:
    from app.core import rls
    rls.uninstall(op.get_bind())
    for col in ("backup_codes", "totp_last_step", "totp_enabled_at", "totp_pending_enc", "totp_secret_enc",
                "token_version"):
        op.drop_column("users", col)
