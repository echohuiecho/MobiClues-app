"""Learning session snapshots for legacy SQLite databases and isolated tests.

Supabase deployments apply the matching SQL migration through Supabase.
"""

from alembic import op
import sqlalchemy as sa

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    if db.dialect.name != "sqlite":
        raise RuntimeError("Apply revision 008 using supabase/migrations")
    if db.scalar(
        sa.text(
            "SELECT count(*) FROM (SELECT user_id FROM sessions WHERE status = 'active' "
            "GROUP BY user_id HAVING count(*) > 1) AS overlapping"
        )
    ):
        raise RuntimeError("Resolve overlapping active sessions before applying revision 008")

    # On a fresh SQLite database revision 001 already created the current model tables.
    if "workflow_version" not in {c["name"] for c in sa.inspect(db).get_columns("sessions")}:
        op.execute(
            "ALTER TABLE sessions ADD COLUMN workflow_version VARCHAR(16) NOT NULL DEFAULT 'legacy' "
            "CONSTRAINT ck_sessions_workflow CHECK (workflow_version = 'legacy' OR "
            "(workflow_version = 'learning_v1' AND max_rounds = 3 AND round_no BETWEEN 1 AND 3))"
        )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_sessions_active_owner "
        "ON sessions(user_id) WHERE status = 'active'"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_sessions_workflow_owner "
        "ON sessions(id, user_id, workflow_version)"
    )
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_turns_session_id_id ON turns(session_id, id)")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_clues_session_id_id ON clues(session_id, id)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS participants (
            user_id VARCHAR(36) PRIMARY KEY NOT NULL REFERENCES users(id),
            participant_id VARCHAR(36) NOT NULL UNIQUE
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS session_rounds (
            session_id VARCHAR(36) NOT NULL, round_no INTEGER NOT NULL,
            user_id VARCHAR(36) NOT NULL REFERENCES participants(user_id),
            workflow_version VARCHAR(16) NOT NULL, phase VARCHAR(16) NOT NULL, level VARCHAR(16),
            photos INTEGER NOT NULL, fusions INTEGER NOT NULL, questions INTEGER NOT NULL,
            debriefed BOOLEAN NOT NULL, turn_sequence INTEGER NOT NULL,
            assessment_turn_id VARCHAR(36), latest_clue_id VARCHAR(36), closed_at DATETIME,
            PRIMARY KEY (session_id, round_no),
            FOREIGN KEY (session_id, user_id, workflow_version)
                REFERENCES sessions(id, user_id, workflow_version),
            FOREIGN KEY (session_id, assessment_turn_id) REFERENCES turns(session_id, id),
            FOREIGN KEY (session_id, latest_clue_id) REFERENCES clues(session_id, id),
            CONSTRAINT ck_rounds_workflow CHECK (workflow_version = 'learning_v1'),
            CONSTRAINT ck_rounds_number CHECK (round_no BETWEEN 1 AND 3),
            CONSTRAINT ck_rounds_photos CHECK (photos BETWEEN 0 AND 5),
            CONSTRAINT ck_rounds_fusions CHECK (fusions BETWEEN 0 AND 1),
            CONSTRAINT ck_rounds_questions CHECK (questions BETWEEN 0 AND 3),
            CONSTRAINT ck_rounds_sequence CHECK (turn_sequence >= 0),
            CONSTRAINT ck_rounds_phase CHECK ((phase = 'opening_probes' AND round_no = 1)
                OR phase = 'discovery' OR (phase IN ('final_submission','revealed') AND round_no=3)),
            CONSTRAINT ck_rounds_level CHECK ((phase='opening_probes' AND level IS NULL)
                OR (phase <> 'opening_probes' AND level IS NOT NULL
                    AND level IN ('NO_KNOWLEDGE','SOME_KNOWLEDGE','KNOWLEDGEABLE')))
        )
    """)


def downgrade() -> None:
    db = op.get_bind()
    if db.dialect.name != "sqlite":
        raise RuntimeError("Supabase schema changes use forward migrations")
    if db.scalar(sa.text("SELECT count(*) FROM sessions WHERE workflow_version <> 'legacy'")):
        raise RuntimeError("Cannot downgrade a database containing learning sessions")
    if db.scalar(sa.text("SELECT count(*) FROM participants")):
        raise RuntimeError("Cannot downgrade a database containing participant mappings")
    op.drop_table("session_rounds")
    op.drop_table("participants")
    for name in (
        "uq_clues_session_id_id",
        "uq_turns_session_id_id",
        "uq_sessions_workflow_owner",
        "uq_sessions_active_owner",
    ):
        op.drop_index(name)
    op.execute("ALTER TABLE sessions DROP COLUMN workflow_version")
