-- Revision 010. Keep existing transcripts and only infer actions with proven provenance.
SET LOCAL search_path TO public, pg_catalog;
DO $$ BEGIN
    IF (SELECT version_num FROM alembic_version) IS DISTINCT FROM '009' THEN
        RAISE EXCEPTION 'Tutoring memory requires revision 009';
    END IF;
END $$;
ALTER TABLE messages ADD COLUMN entry_type varchar(24), ADD COLUMN peer_number integer;
ALTER TABLE events ADD COLUMN sequence_no integer;
CREATE TABLE learning_actions (
	turn_id VARCHAR(36) NOT NULL, 
	session_id VARCHAR(36) NOT NULL, 
	round_no INTEGER NOT NULL, 
	action VARCHAR(20) NOT NULL, 
	PRIMARY KEY (turn_id), 
	FOREIGN KEY(session_id, round_no) REFERENCES session_rounds (session_id, round_no), 
	FOREIGN KEY(session_id, turn_id) REFERENCES turns (session_id, id), 
	CONSTRAINT ck_learning_action CHECK (action IN ('opening','probe_answer','question','item_discussion','debrief','close_round','capture','fusion','final_submission'))
);

CREATE TABLE learner_assessments (
	turn_id VARCHAR(36) NOT NULL, 
	level VARCHAR(20) NOT NULL, 
	rationale TEXT NOT NULL, 
	misconceptions JSON NOT NULL, 
	evidence JSON NOT NULL, 
	PRIMARY KEY (turn_id), 
	CONSTRAINT ck_assessment_level CHECK (level IN ('NO_KNOWLEDGE','SOME_KNOWLEDGE','KNOWLEDGEABLE')), 
	FOREIGN KEY(turn_id) REFERENCES learning_actions (turn_id)
);

CREATE TABLE agent_decisions (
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
);
INSERT INTO learning_actions(turn_id,session_id,round_no,action)
SELECT d.turn_id,d.session_id,d.round_no,i.origin FROM session_discoveries d JOIN items i ON i.id=d.item_id;
INSERT INTO learning_actions(turn_id,session_id,round_no,action)
SELECT turn_id,session_id,3,'final_submission' FROM final_submissions;
WITH ranked AS (
  SELECT id,row_number() OVER (PARTITION BY session_id ORDER BY created_at,id) AS n
  FROM events WHERE session_id IS NOT NULL
) UPDATE events SET sequence_no=(SELECT n FROM ranked WHERE ranked.id=events.id)
WHERE session_id IS NOT NULL;
CREATE UNIQUE INDEX uq_event_session_sequence ON events(session_id,sequence_no);
CREATE FUNCTION public.mobiclues_number_event() RETURNS trigger
LANGUAGE plpgsql SET search_path TO public, pg_catalog AS $$
BEGIN
    IF NEW.session_id IS NOT NULL THEN
        PERFORM id FROM sessions WHERE id=NEW.session_id FOR UPDATE;
        SELECT coalesce(max(sequence_no),0)+1 INTO NEW.sequence_no
            FROM events WHERE session_id=NEW.session_id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER number_event BEFORE INSERT ON events
    FOR EACH ROW EXECUTE FUNCTION public.mobiclues_number_event();
ALTER TABLE learning_actions ENABLE ROW LEVEL SECURITY;
ALTER TABLE learner_assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_decisions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON learning_actions, learner_assessments, agent_decisions FROM PUBLIC, anon, authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON learning_actions, learner_assessments, agent_decisions TO service_role;
-- The application appends events. Maintenance remains available to the database owner.
REVOKE UPDATE, DELETE, TRUNCATE ON events FROM service_role;
REVOKE ALL ON FUNCTION public.mobiclues_number_event() FROM PUBLIC, anon, authenticated;
UPDATE alembic_version SET version_num='010' WHERE version_num='009';
NOTIFY pgrst, 'reload schema';
