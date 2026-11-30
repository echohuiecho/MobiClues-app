-- Runs in one Supabase migration transaction. Legacy games keep their original round and state.
lock table public.sessions in share row exclusive mode;
do $$
begin
    if (select version_num from public.alembic_version) is distinct from '007' then
        raise exception 'Learning sessions require schema 007';
    end if;
    if exists (select 1 from public.sessions where status = 'active'
               group by user_id having count(*) > 1) then
        raise exception 'Resolve overlapping active sessions before applying revision 008';
    end if;
end $$;

alter table public.sessions add column workflow_version varchar(16) not null default 'legacy'
    constraint ck_sessions_workflow check (workflow_version = 'legacy' or
        (workflow_version = 'learning_v1' and max_rounds = 3 and round_no between 1 and 3));
create unique index uq_sessions_active_owner on public.sessions(user_id) where status = 'active';
create unique index uq_sessions_workflow_owner on public.sessions(id, user_id, workflow_version);
create unique index uq_turns_session_id_id on public.turns(session_id, id);
create unique index uq_clues_session_id_id on public.clues(session_id, id);

create table public.participants (
    user_id varchar(36) primary key references public.users(id),
    participant_id varchar(36) not null unique
);
create table public.session_rounds (
    session_id varchar(36) not null,
    round_no integer not null,
    user_id varchar(36) not null references public.participants(user_id),
    workflow_version varchar(16) not null,
    phase varchar(16) not null,
    level varchar(16),
    photos integer not null,
    fusions integer not null,
    questions integer not null,
    debriefed boolean not null,
    turn_sequence integer not null,
    assessment_turn_id varchar(36),
    latest_clue_id varchar(36),
    closed_at timestamp with time zone,
    primary key (session_id, round_no),
    foreign key (session_id, user_id, workflow_version)
        references public.sessions(id, user_id, workflow_version),
    foreign key (session_id, assessment_turn_id) references public.turns(session_id, id),
    foreign key (session_id, latest_clue_id) references public.clues(session_id, id),
    constraint ck_rounds_workflow check (workflow_version = 'learning_v1'),
    constraint ck_rounds_number check (round_no between 1 and 3),
    constraint ck_rounds_photos check (photos between 0 and 5),
    constraint ck_rounds_fusions check (fusions between 0 and 1),
    constraint ck_rounds_questions check (questions between 0 and 3),
    constraint ck_rounds_sequence check (turn_sequence >= 0),
    constraint ck_rounds_phase check ((phase = 'opening_probes' and round_no = 1)
        or phase = 'discovery' or (phase in ('final_submission', 'revealed') and round_no = 3)),
    constraint ck_rounds_level check ((phase = 'opening_probes' and level is null)
        or (phase <> 'opening_probes' and level is not null
            and level in ('NO_KNOWLEDGE', 'SOME_KNOWLEDGE', 'KNOWLEDGEABLE')))
);
alter table public.participants enable row level security;
alter table public.session_rounds enable row level security;
revoke all on public.participants, public.session_rounds from public, anon, authenticated;
grant select, insert, update, delete on public.participants, public.session_rounds to service_role;
update public.alembic_version set version_num = '008' where version_num = '007';
notify pgrst, 'reload schema';
