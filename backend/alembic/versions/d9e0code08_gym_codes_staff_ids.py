"""gym codes and staff ids

Adds organizations.gym_code (POWERFIT, typed at staff login and printed on member/staff IDs),
organizations.staff_seq and org_users.staff_code (S0001). Existing gyms get a code derived from
their name; existing staff get numbers in the order they were added (owner first).

Revision ID: d9e0code08
Revises: c7d8sec07
Create Date: 2026-12-03 20:10:00

"""
import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd9e0code08'
down_revision: Union[str, Sequence[str], None] = 'c7d8sec07'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Frozen copy of app.core.codes suggestion rules (migrations must not change if app code does).
_RESERVED = {
    "ADMIN", "ADMINS", "MANIMA", "GYMOS", "SUPPORT", "HELP", "LOGIN", "SIGNUP", "LOGOUT", "SYSTEM", "ROOT", "STAFF",
    "MEMBER", "MEMBERS", "OWNER", "API", "APP", "WWW", "MAIL", "TEST", "DEMO", "BILLING", "STATUS", "SECURITY",
    "PLATFORM", "NULL", "NONE", "UNDEFINED",
}
_FILLER = {"THE", "GYM", "GYMS", "FITNESS", "CLUB", "CENTRE", "CENTER", "STUDIO", "HEALTH", "AND", "OF", "PVT", "LTD"}


def _base(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", (name or "").upper())
    kept = [w for w in words if w not in _FILLER] or words
    base = "".join(kept)
    if base[:1].isdigit():
        base = "G" + base
    if len(base) < 4:
        base = (base + "GYM")[:12] if base else "GYM"
    if len(base) < 4:
        base = base.ljust(4, "X")
    base = base[:8]
    return base + "GYM" if base in _RESERVED else base


def upgrade() -> None:
    op.add_column('organizations', sa.Column('gym_code', sa.String(length=12), nullable=True))
    op.add_column('organizations', sa.Column('staff_seq', sa.Integer(), server_default='0', nullable=False))
    op.add_column('org_users', sa.Column('staff_code', sa.String(length=12), nullable=True))

    conn = op.get_bind()
    used: set[str] = set()
    for org_id, name in conn.execute(sa.text("SELECT id, name FROM organizations ORDER BY id")).all():
        base = _base(name)
        code, i = base, 1
        while code in used or code in _RESERVED:
            i += 1
            code = f"{base[:12 - len(str(i))]}{i}"
        used.add(code)
        conn.execute(sa.text("UPDATE organizations SET gym_code = :c WHERE id = :i"), {"c": code, "i": org_id})
        staff = conn.execute(sa.text(
            "SELECT id FROM org_users WHERE org_id = :o ORDER BY (role = 'owner') DESC, id"), {"o": org_id}).all()
        for n, (ou_id,) in enumerate(staff, start=1):
            conn.execute(sa.text("UPDATE org_users SET staff_code = :c WHERE id = :i"), {"c": f"S{n:04d}", "i": ou_id})
        conn.execute(sa.text("UPDATE organizations SET staff_seq = :n WHERE id = :i"), {"n": len(staff), "i": org_id})

    op.alter_column('organizations', 'gym_code', nullable=False)
    op.create_index(op.f('ix_organizations_gym_code'), 'organizations', ['gym_code'], unique=True)
    op.create_unique_constraint('uq_org_user_staff_code', 'org_users', ['org_id', 'staff_code'])


def downgrade() -> None:
    op.drop_constraint('uq_org_user_staff_code', 'org_users', type_='unique')
    op.drop_index(op.f('ix_organizations_gym_code'), table_name='organizations')
    op.drop_column('org_users', 'staff_code')
    op.drop_column('organizations', 'staff_seq')
    op.drop_column('organizations', 'gym_code')
