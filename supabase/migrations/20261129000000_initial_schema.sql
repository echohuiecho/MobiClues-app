-- MobiClues initial schema for Supabase Postgres.
--
-- Translated from the server's SQLAlchemy models (server/app/db/models.py), which are the
-- schema the SQLite database had after Alembic revision 007. Column names, types, nullability,
-- check constraints, and foreign keys match the models exactly; server/tests/test_supabase_schema.py
-- fails if the two drift apart.
--
-- Additions that only make sense on Postgres:
--   * server-side defaults for users.role and artifacts.status (Alembic 002 added these too)
--   * indexes on foreign keys and the columns the API filters by (Postgres does not index
--     foreign keys on its own)
--   * row level security on every table, with no policies, and no grants to the Data API roles.
--     Only the FastAPI server reads and writes these tables, through a direct Postgres
--     connection as the `postgres` role. The Supabase anon and authenticated keys see nothing.
--   * an alembic_version row at 007, so `alembic upgrade head` against this database is a no-op.
--
-- JSON columns use `json`, not `jsonb`, to match what SQLAlchemy's JSON type binds.
-- The Supabase CLI runs each migration file in its own transaction.

create table public.users (
	id varchar(36) not null,
	device_id varchar(64) not null,
	display_name varchar(80) not null,
	friend_code varchar(6) not null,
	role varchar(16) not null default 'user',
	password_hash varchar(200),
	consented_at timestamp with time zone,
	created_at timestamp with time zone not null,
	constraint users_pkey primary key (id),
	constraint ck_users_role check (role in ('user', 'admin')),
	constraint users_device_id_key unique (device_id),
	constraint users_friend_code_key unique (friend_code)
);

create table public.artifacts (
	id varchar(80) not null,
	name_en varchar(120) not null,
	name_zh_hant varchar(120) not null,
	aliases json not null,
	theme varchar(40) not null,
	difficulty varchar(8) not null default 'hard',
	profile json not null,
	clue_ladder json not null,
	reveal json not null,
	sources json not null,
	corpus_version varchar(16) not null,
	status varchar(16) not null default 'published',
	created_by varchar(36),
	created_at timestamp with time zone,
	image_prompt text,
	constraint artifacts_pkey primary key (id),
	constraint ck_artifacts_status check (status in ('draft', 'published')),
	constraint artifacts_created_by_fkey foreign key (created_by) references public.users (id)
);

create table public.safety_rejections (
	id varchar(36) not null,
	user_id varchar(36) not null,
	image_sha256 varchar(64) not null,
	reason_code varchar(40) not null,
	detector varchar(40) not null,
	detail json not null,
	created_at timestamp with time zone not null,
	constraint safety_rejections_pkey primary key (id),
	constraint safety_rejections_user_id_fkey foreign key (user_id) references public.users (id)
);

create table public.score_cache (
	image_sha256 varchar(64) not null,
	artifact_id varchar(80) not null,
	prompt_version varchar(16) not null,
	model_id varchar(120) not null,
	result_json json not null,
	constraint score_cache_pkey primary key (image_sha256, artifact_id, prompt_version, model_id),
	constraint score_cache_artifact_id_fkey foreign key (artifact_id) references public.artifacts (id)
);

create table public.sessions (
	id varchar(36) not null,
	user_id varchar(36) not null,
	artifact_id varchar(80) not null,
	status varchar(16) not null,
	round_no integer not null,
	max_rounds integer not null,
	clue_level integer not null,
	best_aggregate double precision,
	version integer not null,
	theme varchar(40),
	fusion_round integer,
	started_at timestamp with time zone not null,
	ended_at timestamp with time zone,
	constraint sessions_pkey primary key (id),
	constraint ck_sessions_status check (status in ('active', 'won', 'ended')),
	constraint sessions_user_id_fkey foreign key (user_id) references public.users (id),
	constraint sessions_artifact_id_fkey foreign key (artifact_id) references public.artifacts (id)
);

create table public.turns (
	id varchar(36) not null,
	session_id varchar(36),
	user_id varchar(36) not null,
	idempotency_key varchar(64) not null,
	kind varchar(16) not null,
	status varchar(16) not null,
	request_hash varchar(64) not null,
	response_json json,
	error_code varchar(40),
	timings_ms json,
	created_at timestamp with time zone not null,
	completed_at timestamp with time zone,
	constraint turns_pkey primary key (id),
	constraint uq_turns_idempotency unique (user_id, idempotency_key),
	constraint ck_turns_kind check (kind in ('capture', 'fusion', 'evaluate', 'guess', 'chat')),
	constraint ck_turns_status check (status in ('pending', 'completed', 'failed', 'rejected')),
	constraint turns_session_id_fkey foreign key (session_id) references public.sessions (id),
	constraint turns_user_id_fkey foreign key (user_id) references public.users (id)
);

create table public.ai_calls (
	id varchar(36) not null,
	turn_id varchar(36),
	agent varchar(16) not null,
	provider varchar(16) not null,
	model_id varchar(120) not null,
	prompt_version varchar(16) not null,
	temperature double precision not null,
	latency_ms integer not null,
	input_tokens integer not null,
	output_tokens integer not null,
	est_cost_usd double precision not null,
	outcome varchar(16) not null,
	created_at timestamp with time zone not null,
	constraint ai_calls_pkey primary key (id),
	constraint ck_ai_calls_outcome check (outcome in ('ok', 'schema_error', 'timeout', 'refused')),
	constraint ai_calls_turn_id_fkey foreign key (turn_id) references public.turns (id)
);

create table public.clues (
	id varchar(36) not null,
	session_id varchar(36) not null,
	turn_id varchar(36) not null,
	level integer not null,
	dimension varchar(16) not null,
	text text not null,
	leak_check_passed boolean not null,
	constraint clues_pkey primary key (id),
	constraint clues_session_id_fkey foreign key (session_id) references public.sessions (id),
	constraint clues_turn_id_fkey foreign key (turn_id) references public.turns (id)
);

create table public.events (
	id varchar(36) not null,
	session_id varchar(36),
	user_id varchar(36) not null,
	turn_id varchar(36),
	type varchar(40) not null,
	payload json not null,
	created_at timestamp with time zone not null,
	constraint events_pkey primary key (id),
	constraint events_session_id_fkey foreign key (session_id) references public.sessions (id),
	constraint events_user_id_fkey foreign key (user_id) references public.users (id),
	constraint events_turn_id_fkey foreign key (turn_id) references public.turns (id)
);

create table public.guesses (
	id varchar(36) not null,
	session_id varchar(36) not null,
	turn_id varchar(36) not null,
	text text not null,
	reason text,
	correct boolean not null,
	method varchar(16) not null,
	confidence double precision not null,
	constraint guesses_pkey primary key (id),
	constraint ck_guesses_method check (method in ('alias', 'fuzzy', 'llm')),
	constraint guesses_session_id_fkey foreign key (session_id) references public.sessions (id),
	constraint guesses_turn_id_fkey foreign key (turn_id) references public.turns (id)
);

create table public.inventory_snapshots (
	id varchar(36) not null,
	user_id varchar(36) not null,
	session_id varchar(36) not null,
	turn_id varchar(36) not null,
	item_ids json not null,
	constraint inventory_snapshots_pkey primary key (id),
	constraint inventory_snapshots_turn_id_key unique (turn_id),
	constraint inventory_snapshots_user_id_fkey foreign key (user_id) references public.users (id),
	constraint inventory_snapshots_session_id_fkey foreign key (session_id) references public.sessions (id),
	constraint inventory_snapshots_turn_id_fkey foreign key (turn_id) references public.turns (id)
);

create table public.items (
	id varchar(36) not null,
	owner_id varchar(36) not null,
	origin varchar(16) not null,
	title varchar(80) not null,
	description text not null,
	markings json not null,
	materials json not null,
	visual_features json not null,
	image_sha256 varchar(64),
	parent_a_id varchar(36),
	parent_b_id varchar(36),
	created_turn_id varchar(36),
	created_at timestamp with time zone not null,
	discarded_at timestamp with time zone,
	constraint items_pkey primary key (id),
	constraint ck_items_origin check (origin in ('capture', 'fusion', 'trade', 'starter')),
	constraint items_owner_id_fkey foreign key (owner_id) references public.users (id),
	constraint items_parent_a_id_fkey foreign key (parent_a_id) references public.items (id),
	constraint items_parent_b_id_fkey foreign key (parent_b_id) references public.items (id),
	constraint items_created_turn_id_fkey foreign key (created_turn_id) references public.turns (id)
);

create table public.item_scores (
	id varchar(36) not null,
	item_id varchar(36) not null,
	artifact_id varchar(80) not null,
	session_id varchar(36) not null,
	conceptual double precision not null,
	cultural double precision not null,
	visual double precision not null,
	aggregate double precision not null,
	tier varchar(4) not null,
	evidence json not null,
	samples json not null,
	prompt_version varchar(16) not null,
	model_id varchar(120) not null,
	turn_id varchar(36) not null,
	scored_at timestamp with time zone not null,
	constraint item_scores_pkey primary key (id),
	constraint ck_score_conceptual check (conceptual >= 0 and conceptual <= 10),
	constraint ck_score_cultural check (cultural >= 0 and cultural <= 10),
	constraint ck_score_visual check (visual >= 0 and visual <= 10),
	constraint ck_score_aggregate check (aggregate >= 0 and aggregate <= 10),
	constraint ck_score_tier check (tier in ('U', 'N', 'R', 'SR', 'SSR', 'UR')),
	constraint item_scores_item_id_fkey foreign key (item_id) references public.items (id),
	constraint item_scores_artifact_id_fkey foreign key (artifact_id) references public.artifacts (id),
	constraint item_scores_session_id_fkey foreign key (session_id) references public.sessions (id),
	constraint item_scores_turn_id_fkey foreign key (turn_id) references public.turns (id)
);

create table public.messages (
	id varchar(36) not null,
	session_id varchar(36),
	turn_id varchar(36),
	role varchar(16) not null,
	agent varchar(16),
	text text not null,
	attachment_item_id varchar(36),
	created_at timestamp with time zone not null,
	constraint messages_pkey primary key (id),
	constraint ck_messages_role check (role in ('user', 'agent', 'system')),
	constraint ck_messages_agent check (
		agent is null
		or agent in ('curator', 'alchemist', 'assessor', 'tutor', 'referee', 'merchant', 'guardian')
	),
	constraint messages_session_id_fkey foreign key (session_id) references public.sessions (id),
	constraint messages_turn_id_fkey foreign key (turn_id) references public.turns (id),
	constraint messages_attachment_item_id_fkey foreign key (attachment_item_id) references public.items (id)
);

create table public.trades (
	id varchar(36) not null,
	from_user_id varchar(36) not null,
	to_user_id varchar(36) not null,
	offered_item_id varchar(36) not null,
	requested_item_id varchar(36),
	status varchar(16) not null,
	version integer not null,
	created_at timestamp with time zone not null,
	resolved_at timestamp with time zone,
	constraint trades_pkey primary key (id),
	constraint ck_trades_status check (status in ('open', 'accepted', 'declined', 'cancelled')),
	constraint trades_from_user_id_fkey foreign key (from_user_id) references public.users (id),
	constraint trades_to_user_id_fkey foreign key (to_user_id) references public.users (id),
	constraint trades_offered_item_id_fkey foreign key (offered_item_id) references public.items (id),
	constraint trades_requested_item_id_fkey foreign key (requested_item_id) references public.items (id)
);

-- The one index the models declare.
create index ix_messages_session_created on public.messages (session_id, created_at);

-- Foreign keys and filter columns.
create index ix_artifacts_status_difficulty_theme on public.artifacts (status, difficulty, theme);
create index ix_artifacts_created_by on public.artifacts (created_by);
create index ix_safety_rejections_user_id on public.safety_rejections (user_id);
create index ix_score_cache_artifact_id on public.score_cache (artifact_id);
create index ix_sessions_user_id_status on public.sessions (user_id, status);
create index ix_sessions_artifact_id on public.sessions (artifact_id);
create index ix_turns_session_id on public.turns (session_id);
create index ix_ai_calls_turn_id on public.ai_calls (turn_id);
create index ix_ai_calls_created_at on public.ai_calls (created_at);
create index ix_clues_session_id on public.clues (session_id);
create index ix_clues_turn_id on public.clues (turn_id);
create index ix_events_session_id on public.events (session_id);
create index ix_events_user_id on public.events (user_id);
create index ix_events_turn_id on public.events (turn_id);
create index ix_guesses_session_id on public.guesses (session_id);
create index ix_guesses_turn_id on public.guesses (turn_id);
create index ix_inventory_snapshots_user_id on public.inventory_snapshots (user_id);
create index ix_inventory_snapshots_session_id on public.inventory_snapshots (session_id);
create index ix_items_owner_id on public.items (owner_id);
create index ix_items_parent_a_id on public.items (parent_a_id);
create index ix_items_parent_b_id on public.items (parent_b_id);
create index ix_items_created_turn_id on public.items (created_turn_id);
create index ix_item_scores_item_id on public.item_scores (item_id);
create index ix_item_scores_artifact_id on public.item_scores (artifact_id);
create index ix_item_scores_session_id on public.item_scores (session_id);
create index ix_item_scores_turn_id on public.item_scores (turn_id);
create index ix_messages_turn_id on public.messages (turn_id);
create index ix_messages_attachment_item_id on public.messages (attachment_item_id);
create index ix_trades_from_user_id on public.trades (from_user_id);
create index ix_trades_to_user_id on public.trades (to_user_id);
create index ix_trades_offered_item_id on public.trades (offered_item_id);
create index ix_trades_requested_item_id on public.trades (requested_item_id);

-- Alembic bookkeeping: this database already matches revision 007.
create table public.alembic_version (
	version_num varchar(32) not null,
	constraint alembic_version_pkc primary key (version_num)
);
insert into public.alembic_version (version_num) values ('007');

-- Lock the tables away from the Supabase Data API. The server connects as `postgres`,
-- which owns the tables and bypasses row level security.
do $$
declare
	t text;
begin
	foreach t in array array[
		'users', 'artifacts', 'safety_rejections', 'score_cache', 'sessions', 'turns',
		'ai_calls', 'clues', 'events', 'guesses', 'inventory_snapshots', 'items',
		'item_scores', 'messages', 'trades', 'alembic_version'
	]
	loop
		execute format('alter table public.%I enable row level security', t);
		execute format('revoke all on table public.%I from anon, authenticated', t);
	end loop;
end
$$;
