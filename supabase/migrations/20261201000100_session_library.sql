begin;
alter table public.sessions
    add column title varchar(80),
    add column deleted_at timestamptz,
    add column multiple_sessions boolean not null default false;
drop index public.uq_sessions_active_owner;
create unique index uq_sessions_active_owner on public.sessions(user_id)
    where status = 'active' and not multiple_sessions;
update public.alembic_version set version_num = '012' where version_num = '011';
commit;
