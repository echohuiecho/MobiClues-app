"""Let a chat message exist without an expedition.

Revision ID: 003
Revises: 002
Create Date: 2026-11-22

A fresh database already allows a null session, because revision 001 builds
the tables from the current models. This revision only relaxes older databases.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect, text

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "messages" not in inspect(bind).get_table_names():
        return
    op.execute(text('DROP TABLE IF EXISTS "_alembic_tmp_messages"'))
    columns = {column["name"]: column for column in inspect(bind).get_columns("messages")}
    session = columns.get("session_id")
    if session is not None and session.get("nullable"):
        return
    with op.batch_alter_table("messages") as batch:
        batch.alter_column("session_id", existing_type=sa.String(36), nullable=True)


def downgrade() -> None:
    op.execute(text('DROP TABLE IF EXISTS "_alembic_tmp_messages"'))
    with op.batch_alter_table("messages") as batch:
        batch.alter_column("session_id", existing_type=sa.String(36), nullable=False)
