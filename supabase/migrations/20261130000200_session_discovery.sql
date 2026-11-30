-- Supabase runs the file in a single transaction. Existing inventory stays in the legacy workflow.
SET LOCAL search_path TO public, pg_catalog;
DO $$
BEGIN
    IF (SELECT version_num FROM public.alembic_version) IS DISTINCT FROM '008' THEN
        RAISE EXCEPTION 'Session discovery requires revision 008';
    END IF;
END $$;

CREATE UNIQUE INDEX uq_item_score_discovery ON item_scores(session_id, item_id, turn_id, id);
CREATE UNIQUE INDEX uq_clue_discovery ON clues(session_id, turn_id, id);
CREATE TABLE session_discoveries (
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
);
CREATE TABLE final_submissions (
    session_id varchar(36) PRIMARY KEY REFERENCES sessions(id),
    item_id varchar(36) NOT NULL,
    turn_id varchar(36) NOT NULL UNIQUE,
    FOREIGN KEY (session_id, item_id) REFERENCES session_discoveries(session_id, item_id),
    FOREIGN KEY (session_id, turn_id) REFERENCES turns(session_id, id)
);
ALTER TABLE session_discoveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE final_submissions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON session_discoveries, final_submissions FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON session_discoveries, final_submissions TO service_role;
UPDATE alembic_version SET version_num = '009' WHERE version_num = '008';
NOTIFY pgrst, 'reload schema';
