"""Product renamed from Gym-OS to Gymozo: update the feature catalogue text stored in the database.

Revision ID: n6o7brand18
Revises: m5n6wl17
"""
from typing import Sequence, Union

from alembic import op

revision: str = "n6o7brand18"
down_revision: Union[str, Sequence[str], None] = "m5n6wl17"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _swap(old: str, new: str) -> None:
    op.execute(
        f"UPDATE features SET name = replace(name, '{old}', '{new}'), "
        f"description = replace(description, '{old}', '{new}') "
        f"WHERE name LIKE '%{old}%' OR description LIKE '%{old}%'"
    )


def upgrade() -> None:
    _swap("Gym-OS", "Gymozo")


def downgrade() -> None:
    _swap("Gymozo", "Gym-OS")
