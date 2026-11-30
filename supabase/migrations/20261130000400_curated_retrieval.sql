CREATE TABLE IF NOT EXISTS corpus_revisions (
    id VARCHAR(64) PRIMARY KEY NOT NULL,
    artifact_id VARCHAR(80) NOT NULL REFERENCES artifacts(id),
    track VARCHAR(40) NOT NULL,
    document JSON NOT NULL,
    embeddings JSON NOT NULL
);
CREATE TABLE IF NOT EXISTS corpus_publications (
    artifact_id VARCHAR(80) PRIMARY KEY NOT NULL REFERENCES artifacts(id),
    revision_id VARCHAR(64) NOT NULL REFERENCES corpus_revisions(id)
);
CREATE TABLE IF NOT EXISTS session_corpora (
    session_id VARCHAR(36) PRIMARY KEY NOT NULL REFERENCES sessions(id),
    target_revision VARCHAR(64) NOT NULL REFERENCES corpus_revisions(id),
    track_revisions JSON NOT NULL
);

ALTER TABLE corpus_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE corpus_publications ENABLE ROW LEVEL SECURITY;
ALTER TABLE session_corpora ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON corpus_revisions, corpus_publications, session_corpora FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON corpus_revisions, session_corpora TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON corpus_publications TO service_role;
UPDATE alembic_version SET version_num='011' WHERE version_num='010';
NOTIFY pgrst, 'reload schema';
