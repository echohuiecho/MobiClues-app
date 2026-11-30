"""Session-scoped discoveries and final selections. Supabase uses its matching SQL migration."""

import sqlalchemy as sa
from alembic import op

revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    if db.dialect.name != "sqlite":
        raise RuntimeError("Apply revision 009 using supabase/migrations")
    # Revision 001 creates the current model schema on a clean install.
    op.execute("""
CREATE UNIQUE INDEX IF NOT EXISTS uq_item_score_discovery ON item_scores(session_id, item_id, turn_id, id)
""")
    op.execute("""
CREATE UNIQUE INDEX IF NOT EXISTS uq_clue_discovery ON clues(session_id, turn_id, id)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS session_discoveries (
    item_id varchar(36) PRIMARY KEY REFERENCES items(id),
    session_id varchar(36) NOT NULL,
    round_no integer NOT NULL,
    turn_id varchar(36) NOT NULL UNIQUE,
    score_id varchar(36) NOT NULL,
    clue_id varchar(36) NOT NULL,
    parent_a_id varchar(36),
    parent_b_id varchar(36),
    attributes json NOT NULL,
    lineage json,
    learner_note text,
    policy_version varchar(32) NOT NULL,
    profile_version varchar(64) NOT NULL,
    CONSTRAINT uq_discovery_session_item UNIQUE (session_id, item_id),
    CONSTRAINT ck_discovery_parents CHECK (
        (parent_a_id IS NULL AND parent_b_id IS NULL) OR
        (parent_a_id IS NOT NULL AND parent_b_id IS NOT NULL AND parent_a_id <> parent_b_id
         AND item_id <> parent_a_id AND item_id <> parent_b_id)
    ),
    FOREIGN KEY (session_id, round_no) REFERENCES session_rounds(session_id, round_no),
    FOREIGN KEY (session_id, item_id, turn_id, score_id) REFERENCES item_scores(session_id, item_id, turn_id, id),
    FOREIGN KEY (session_id, turn_id, clue_id) REFERENCES clues(session_id, turn_id, id),
    FOREIGN KEY (session_id, parent_a_id) REFERENCES session_discoveries(session_id, item_id),
    FOREIGN KEY (session_id, parent_b_id) REFERENCES session_discoveries(session_id, item_id)
)
""")
    op.execute("""
CREATE TABLE IF NOT EXISTS final_submissions (
    session_id varchar(36) PRIMARY KEY REFERENCES sessions(id),
    item_id varchar(36) NOT NULL,
    turn_id varchar(36) NOT NULL UNIQUE,
    FOREIGN KEY (session_id, item_id) REFERENCES session_discoveries(session_id, item_id),
    FOREIGN KEY (session_id, turn_id) REFERENCES turns(session_id, id)
)
""")


def downgrade() -> None:
    db = op.get_bind()
    if db.dialect.name != "sqlite":
        raise RuntimeError("Supabase schema changes use forward migrations")
    if db.scalar(sa.text("SELECT count(*) FROM session_discoveries")):
        raise RuntimeError("Cannot discard recorded learning discoveries")
    op.drop_table("final_submissions")
    op.drop_table("session_discoveries")
    op.drop_index("uq_clue_discovery")
    op.drop_index("uq_item_score_discovery")
