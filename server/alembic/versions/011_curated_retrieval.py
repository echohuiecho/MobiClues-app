"""Pin curated corpus publications and track membership at assignment."""

from alembic import op

revision = "011"
down_revision = "010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS corpus_revisions (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    artifact_id VARCHAR(80) NOT NULL REFERENCES artifacts(id),
    track VARCHAR(40) NOT NULL,
    document JSON NOT NULL,
    embeddings JSON NOT NULL
)""")
    op.execute("""CREATE TABLE IF NOT EXISTS corpus_publications (
    artifact_id VARCHAR(80) PRIMARY KEY NOT NULL REFERENCES artifacts(id),
    revision_id VARCHAR(64) NOT NULL REFERENCES corpus_revisions(id)
)""")
    op.execute("""CREATE TABLE IF NOT EXISTS session_corpora (
    session_id VARCHAR(36) PRIMARY KEY NOT NULL REFERENCES sessions(id),
    target_revision VARCHAR(64) NOT NULL REFERENCES corpus_revisions(id),
    track_revisions JSON NOT NULL
)""")


def downgrade() -> None:
    for name in ("session_corpora", "corpus_publications", "corpus_revisions"):
        op.drop_table(name)
