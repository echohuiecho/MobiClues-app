begin;
create table public.track_assignments (
    track varchar(40) primary key,
    artifact_id varchar(80) not null references public.corpus_publications(artifact_id) on delete cascade
);
alter table public.track_assignments enable row level security;
revoke all on public.track_assignments from public, anon, authenticated;
grant select, insert, update, delete on public.track_assignments to service_role;
alter table public.sessions add column assignment_no integer;
create unique index uq_sessions_learner_assignment on public.sessions(user_id, assignment_no);
update public.alembic_version set version_num = '013' where version_num = '012';
notify pgrst, 'reload schema';
commit;
