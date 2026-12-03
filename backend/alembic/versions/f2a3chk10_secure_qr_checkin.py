"""secure QR check-in: branch location rules, opening hours, check-in attempts log

- branches: geofence_meters is renamed to checkin_radius_m (kept within the new 50-1000 m limits), plus
  checkin_min_gap_hours, checkin_location_required and opening_hours.
- attendance: recorded_by (desk staff for manual check-ins) and flags (suspicious-but-allowed marks).
- checkin_attempts: every member check-in try, accepted or refused. Stores distance and accuracy only,
  never the phone's coordinates. Covered by row-level security like every other org_id table.

Revision ID: f2a3chk10
Revises: e1f2theme09
Create Date: 2026-12-03 22:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f2a3chk10"
down_revision: Union[str, Sequence[str], None] = "e1f2theme09"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("branches", "geofence_meters", new_column_name="checkin_radius_m")
    op.execute("UPDATE branches SET checkin_radius_m = LEAST(GREATEST(COALESCE(checkin_radius_m, 150), 50), 1000)")
    op.alter_column("branches", "checkin_radius_m", server_default="150", nullable=False)
    op.add_column("branches", sa.Column("checkin_min_gap_hours", sa.Integer(), server_default="4", nullable=False))
    op.add_column("branches", sa.Column("checkin_location_required", sa.Boolean(), server_default="true",
                                        nullable=False))
    op.add_column("branches", sa.Column("opening_hours", sa.JSON()))
    op.create_check_constraint("ck_branch_checkin_radius", "branches", "checkin_radius_m BETWEEN 50 AND 1000")
    op.create_check_constraint("ck_branch_checkin_gap", "branches", "checkin_min_gap_hours BETWEEN 1 AND 24")
    op.create_check_constraint("ck_branch_lat", "branches", "latitude IS NULL OR latitude BETWEEN -90 AND 90")
    op.create_check_constraint("ck_branch_lng", "branches", "longitude IS NULL OR longitude BETWEEN -180 AND 180")

    op.add_column("attendance", sa.Column("recorded_by", sa.Integer(),
                                          sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("attendance", sa.Column("flags", sa.JSON()))

    op.create_table(
        "checkin_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("org_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("members.id", ondelete="SET NULL")),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("attendance_id", sa.Integer(), sa.ForeignKey("attendance.id", ondelete="SET NULL")),
        sa.Column("source", sa.String(20), nullable=False, server_default="qr_location"),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("reason", sa.String(30)),
        sa.Column("distance_m", sa.Integer()),
        sa.Column("accuracy_m", sa.Integer()),
        sa.Column("flags", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("ip", sa.String(64)),
        sa.Column("user_agent", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_checkin_attempts_branch_id", "checkin_attempts", ["branch_id"])
    op.create_index("ix_checkin_attempt_org_time", "checkin_attempts", ["org_id", "created_at"])
    op.create_index("ix_checkin_attempt_member_time", "checkin_attempts", ["member_id", "created_at"])

    # the new table has org_id: give it the same row-level security policy as every other gym table
    from app.core import rls
    conn = op.get_bind()
    conn.exec_driver_sql("SAVEPOINT rls_setup")
    try:
        rls.install(conn)
        conn.exec_driver_sql("RELEASE SAVEPOINT rls_setup")
    except Exception as e:  # noqa: BLE001
        conn.exec_driver_sql("ROLLBACK TO SAVEPOINT rls_setup")
        print(f"WARNING: row-level security not installed for checkin_attempts ({e.__class__.__name__}: {e}). "
              "Run: python -m app.core.rls_install")


def downgrade() -> None:
    op.drop_table("checkin_attempts")
    op.drop_column("attendance", "flags")
    op.drop_column("attendance", "recorded_by")
    for ck in ("ck_branch_lng", "ck_branch_lat", "ck_branch_checkin_gap", "ck_branch_checkin_radius"):
        op.drop_constraint(ck, "branches", type_="check")
    op.drop_column("branches", "opening_hours")
    op.drop_column("branches", "checkin_location_required")
    op.drop_column("branches", "checkin_min_gap_hours")
    op.alter_column("branches", "checkin_radius_m", new_column_name="geofence_meters", server_default=None)
