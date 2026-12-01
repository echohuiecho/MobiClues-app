"""Educator assignment policy and optimistic ordering of simultaneous learner starts."""

import sqlalchemy as sa
from alembic import op

revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    if "assignment_no" not in {c["name"] for c in sa.inspect(db).get_columns("sessions")}:
        op.add_column("sessions", sa.Column("assignment_no", sa.Integer()))
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_sessions_learner_assignment ON sessions(user_id, assignment_no)"
    )
    op.execute("""CREATE TABLE IF NOT EXISTS track_assignments (
        track VARCHAR(40) PRIMARY KEY NOT NULL,
        artifact_id VARCHAR(80) NOT NULL REFERENCES corpus_publications(artifact_id) ON DELETE CASCADE
    )""")


def downgrade() -> None:
    op.drop_table("track_assignments")
    op.drop_index("uq_sessions_learner_assignment", table_name="sessions")
    op.drop_column("sessions", "assignment_no")
