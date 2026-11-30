"""Record tutoring actions, learner assessments, agent decisions and ordered events."""

import sqlalchemy as sa
from alembic import op

revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    if db.dialect.name != "sqlite":
        raise RuntimeError("Apply the matching Supabase migration")
    for table, column in [
        ("messages", sa.Column("entry_type", sa.String(24))),
        ("messages", sa.Column("peer_number", sa.Integer())),
        ("events", sa.Column("sequence_no", sa.Integer())),
    ]:
        if column.name not in {c["name"] for c in sa.inspect(db).get_columns(table)}:
            op.add_column(table, column)
    op.execute("""CREATE TABLE IF NOT EXISTS learning_actions (
	turn_id VARCHAR(36) NOT NULL, 
	session_id VARCHAR(36) NOT NULL, 
	round_no INTEGER NOT NULL, 
	action VARCHAR(20) NOT NULL, 
	PRIMARY KEY (turn_id), 
	FOREIGN KEY(session_id, round_no) REFERENCES session_rounds (session_id, round_no), 
	FOREIGN KEY(session_id, turn_id) REFERENCES turns (session_id, id), 
	CONSTRAINT ck_learning_action CHECK (action IN ('opening','probe_answer','question','item_discussion','debrief','close_round','capture','fusion','final_submission'))
)""")
    op.execute("""CREATE TABLE IF NOT EXISTS learner_assessments (
	turn_id VARCHAR(36) NOT NULL, 
	level VARCHAR(20) NOT NULL, 
	rationale TEXT NOT NULL, 
	misconceptions JSON NOT NULL, 
	evidence JSON NOT NULL, 
	PRIMARY KEY (turn_id), 
	CONSTRAINT ck_assessment_level CHECK (level IN ('NO_KNOWLEDGE','SOME_KNOWLEDGE','KNOWLEDGEABLE')), 
	FOREIGN KEY(turn_id) REFERENCES learning_actions (turn_id)
)""")
    op.execute("""CREATE TABLE IF NOT EXISTS agent_decisions (
	id VARCHAR(36) NOT NULL, 
	turn_id VARCHAR(36) NOT NULL, 
	node VARCHAR(24) NOT NULL, 
	prompt_version VARCHAR(16) NOT NULL, 
	output JSON NOT NULL, 
	evidence_ids JSON NOT NULL, 
	ai_call_id VARCHAR(36), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_decision_turn_node UNIQUE (turn_id, node), 
	FOREIGN KEY(turn_id) REFERENCES learning_actions (turn_id), 
	UNIQUE (ai_call_id), 
	FOREIGN KEY(ai_call_id) REFERENCES ai_calls (id)
)""")
    op.execute("""INSERT INTO learning_actions(turn_id,session_id,round_no,action)
SELECT d.turn_id,d.session_id,d.round_no,i.origin FROM session_discoveries d JOIN items i ON i.id=d.item_id""")
    op.execute("""INSERT INTO learning_actions(turn_id,session_id,round_no,action)
SELECT turn_id,session_id,3,'final_submission' FROM final_submissions""")
    op.execute("""WITH ranked AS (
  SELECT id,row_number() OVER (PARTITION BY session_id ORDER BY created_at,id) AS n
  FROM events WHERE session_id IS NOT NULL
) UPDATE events SET sequence_no=(SELECT n FROM ranked WHERE ranked.id=events.id)
WHERE session_id IS NOT NULL""")
    op.execute(
        """CREATE UNIQUE INDEX IF NOT EXISTS uq_event_session_sequence ON events(session_id,sequence_no)"""
    )
    op.execute("""CREATE TRIGGER number_event AFTER INSERT ON events WHEN NEW.session_id IS NOT NULL
BEGIN UPDATE events SET sequence_no=(SELECT coalesce(max(sequence_no),0)+1 FROM events WHERE session_id=NEW.session_id)
WHERE id=NEW.id; END""")


def downgrade() -> None:
    db = op.get_bind()
    if db.scalar(sa.text("SELECT count(*) FROM agent_decisions")) or db.scalar(
        sa.text(
            "SELECT count(*) FROM learning_actions WHERE action NOT IN ('capture','fusion','final_submission')"
        )
    ):
        raise RuntimeError("Cannot discard tutoring history")
    op.execute("DROP TRIGGER number_event")
    op.drop_index("uq_event_session_sequence")
    op.drop_column("events", "sequence_no")
    op.drop_column("messages", "entry_type")
    op.drop_column("messages", "peer_number")
    for table in ("agent_decisions", "learner_assessments", "learning_actions"):
        op.drop_table(table)
