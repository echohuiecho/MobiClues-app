"""Store a password hash on a user.

Revision ID: 007
Revises: 006
Create Date: 2026-11-23

Fresh databases already have the column, because revision 001 builds the
tables from the current models. Older databases gain a nullable hash so
existing device accounts keep working.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "users" not in inspect(bind).get_table_names():
        return
    columns = {column["name"] for column in inspect(bind).get_columns("users")}
    if "password_hash" in columns:
        return
    op.add_column("users", sa.Column("password_hash", sa.String(length=200), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    if "users" not in inspect(bind).get_table_names():
        return
    columns = {column["name"] for column in inspect(bind).get_columns("users")}
    if "password_hash" not in columns:
        return
    with op.batch_alter_table("users") as batch:
        batch.drop_column("password_hash")
