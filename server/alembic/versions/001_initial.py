"""Fifteen tables for sessions, inventory, and the research log.

Revision ID: 001
Revises:
Create Date: 2026-11-20
"""

from alembic import op

from app.db.base import Base

import app.db.models  # noqa: F401

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())
