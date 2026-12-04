"""white-label: the gym's own app (brand images, member home banners, custom domain); white_label becomes opt-in

Revision ID: l2m3wl16
Revises: k1l2lead15
Create Date: 2026-12-05 18:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "l2m3wl16"
down_revision: Union[str, Sequence[str], None] = "k1l2lead15"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAME = "White-label: the gym's own app (logo, banners, branded logins, no Gym-OS branding)"
OLD_NAME = "White-label branding"


def upgrade() -> None:
    op.create_table(
        "brand_assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("content_type", sa.String(20), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("sha", sa.String(16), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("height", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_brand_assets_org_id", "brand_assets", ["org_id"])
    op.create_table(
        "gym_banners",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(14), nullable=False, server_default="offer"),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("body", sa.String(200), nullable=False, server_default=""),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("brand_assets.id", ondelete="SET NULL")),
        sa.Column("link_url", sa.String(300), nullable=False, server_default=""),
        sa.Column("starts_on", sa.Date()),
        sa.Column("ends_on", sa.Date()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_gym_banners_org_id", "gym_banners", ["org_id"])
    op.add_column("organizations", sa.Column("custom_domain", sa.String(253), nullable=True))
    op.create_unique_constraint("uq_organizations_custom_domain", "organizations", ["custom_domain"])

    conn = op.get_bind()
    from app.core.catalog import WHITE_LABEL_DESCRIPTION
    conn.execute(sa.text("UPDATE features SET name = :n, description = :d WHERE key = 'white_label'"),
                 {"n": NAME, "d": WHITE_LABEL_DESCRIPTION})
    # Opt-in from now on: Manima switches it on per gym. Gyms that already use the old white-label settings
    # (a logo link or colour) keep it through a per-gym switch, so nothing changes for them.
    conn.execute(sa.text("""
        INSERT INTO org_feature_overrides (org_id, feature_key, enabled, note)
        SELECT o.id, 'white_label', true, 'kept on when white-label became an add-on'
        FROM organizations o JOIN plan_features pf ON pf.plan_id = o.plan_id AND pf.feature_key = 'white_label'
        WHERE (o.branding::jsonb ? 'logo_url' AND coalesce(o.branding::jsonb ->> 'logo_url', '') <> '')
          AND NOT EXISTS (SELECT 1 FROM org_feature_overrides x WHERE x.org_id = o.id AND x.feature_key = 'white_label')
    """))
    conn.execute(sa.text("DELETE FROM plan_features WHERE feature_key = 'white_label'"))

    from app.core import rls
    conn.exec_driver_sql("SAVEPOINT rls_setup")
    try:
        rls.install(conn)
        conn.exec_driver_sql("RELEASE SAVEPOINT rls_setup")
    except Exception as e:  # noqa: BLE001
        conn.exec_driver_sql("ROLLBACK TO SAVEPOINT rls_setup")
        print(f"WARNING: row-level security not installed for brand_assets/gym_banners ({e.__class__.__name__}: {e}). "
              "Run: python -m app.core.rls_install")


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("UPDATE features SET name = :n WHERE key = 'white_label'"), {"n": OLD_NAME})
    conn.execute(sa.text("INSERT INTO plan_features (plan_id, feature_key) SELECT id, 'white_label' FROM plans "
                         "WHERE code = 'premium' ON CONFLICT DO NOTHING"))
    op.drop_constraint("uq_organizations_custom_domain", "organizations", type_="unique")
    op.drop_column("organizations", "custom_domain")
    op.drop_table("gym_banners")
    op.drop_table("brand_assets")
