"""Allow the Uncertain (U) score tier.

Revision ID: 006
Revises: 005
Create Date: 2026-11-23

A capture that names a corpus artifact other than the hidden one stores tier U
instead of a rarity. Fresh databases get the wider check from the models.
Older databases recreate the item_scores check constraint.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "item_scores" not in inspect(bind).get_table_names():
        return
    with op.batch_alter_table("item_scores") as batch:
        batch.drop_constraint("ck_score_tier", type_="check")
        batch.create_check_constraint(
            "ck_score_tier",
            "tier IN ('U', 'N', 'R', 'SR', 'SSR', 'UR')",
        )


def downgrade() -> None:
    bind = op.get_bind()
    if "item_scores" not in inspect(bind).get_table_names():
        return
    op.execute(sa.text("UPDATE item_scores SET tier = 'N' WHERE tier = 'U'"))
    with op.batch_alter_table("item_scores") as batch:
        batch.drop_constraint("ck_score_tier", type_="check")
        batch.create_check_constraint(
            "ck_score_tier",
            "tier IN ('N', 'R', 'SR', 'SSR', 'UR')",
        )
