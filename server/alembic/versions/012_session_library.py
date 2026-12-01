"""Named learning sessions and owner-scoped session libraries."""

import sqlalchemy as sa
from alembic import op

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    if db.dialect.name != "sqlite":
        raise RuntimeError("Apply revision 012 using supabase/migrations")
    columns = {c["name"] for c in sa.inspect(db).get_columns("sessions")}
    if "multiple_sessions" not in columns:
        op.add_column("sessions", sa.Column("title", sa.String(80)))
        op.add_column("sessions", sa.Column("deleted_at", sa.DateTime(timezone=True)))
        op.add_column(
            "sessions",
            sa.Column("multiple_sessions", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    op.drop_index("uq_sessions_active_owner", table_name="sessions")
    op.execute(
        "CREATE UNIQUE INDEX uq_sessions_active_owner ON sessions(user_id) WHERE status = 'active' AND NOT multiple_sessions"
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT count(*) FROM (SELECT user_id FROM sessions WHERE status='active' GROUP BY user_id HAVING count(*)>1)"
        )
    ):
        raise RuntimeError("Resolve overlapping active sessions before downgrading")
    op.drop_index("uq_sessions_active_owner", table_name="sessions")
    op.execute(
        "CREATE UNIQUE INDEX uq_sessions_active_owner ON sessions(user_id) WHERE status = 'active'"
    )
    for name in ("multiple_sessions", "title", "deleted_at"):
        op.drop_column("sessions", name)
