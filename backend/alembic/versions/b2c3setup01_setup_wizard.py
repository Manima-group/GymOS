"""setup wizard: organizations.setup_state + went_live_at

Revision ID: b2c3setup01
Revises: a81e5024b605
Create Date: 2026-12-03 16:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3setup01"
down_revision: Union[str, Sequence[str], None] = "a81e5024b605"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("setup_state", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("organizations", sa.Column("went_live_at", sa.DateTime(timezone=True), nullable=True))
    # Gyms that existed before the setup wizard are already operating: keep them live.
    op.execute("UPDATE organizations SET went_live_at = created_at WHERE went_live_at IS NULL")


def downgrade() -> None:
    op.drop_column("organizations", "went_live_at")
    op.drop_column("organizations", "setup_state")
