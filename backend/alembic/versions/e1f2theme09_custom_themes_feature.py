"""custom themes feature

Adds the opt-in `custom_themes` feature (paid add-on for Plus and Premium gyms). It is in no plan by
default; Manima switches it on per gym. The theme itself lives in organizations.branding["theme"].

Revision ID: e1f2theme09
Revises: d9e0code08
Create Date: 2026-12-03 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'e1f2theme09'
down_revision: Union[str, Sequence[str], None] = 'd9e0code08'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DESCRIPTION = ("Paid add-on for Plus and Premium gyms: five premium themes with their own animations, or "
               "three custom colors set by Manima. Applies to every staff screen and the member app.")


def upgrade() -> None:
    conn = op.get_bind()
    exists = conn.execute(sa.text("SELECT 1 FROM features WHERE key = 'custom_themes'")).first()
    if not exists:
        conn.execute(sa.text("INSERT INTO features (key, name, category, description, is_globally_enabled) "
                             "VALUES ('custom_themes', 'Custom themes (Plus & Premium add-on)', 'premium', :d, true)"),
                     {"d": DESCRIPTION})


def downgrade() -> None:
    op.execute("DELETE FROM org_feature_overrides WHERE feature_key = 'custom_themes'")
    op.execute("DELETE FROM plan_features WHERE feature_key = 'custom_themes'")
    op.execute("DELETE FROM features WHERE key = 'custom_themes'")
