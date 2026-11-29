-- The FastAPI server's path to the database through the Supabase Data API (PostgREST).
--
-- The server keeps its SQLAlchemy models and queries. Its "supabase" driver
-- (server/app/db/supabase_rpc.py) sends them here with only SUPABASE_URL and the
-- service-role key. No database password is needed at run time.
--
--   * A read is one call: [select] with persist = true.
--   * A transaction's writes are buffered on the server and sent in one call at commit,
--     with persist = true. One PostgREST call is one Postgres transaction, so a turn still
--     commits all or nothing.
--   * A read that must see writes not yet committed (SQLAlchemy autoflush) sends
--     buffered writes + the read with persist = false: everything runs, the read's rows are
--     kept, and the writes are rolled back. The writes run again for real at commit.
--
-- Each statement is {"sql": text, "params": json array, "kind": "query" | "exec", "expect": int}.
-- Placeholders in "sql" are ($1->>N), where $1 is the params array, so values are never
-- spliced into SQL text. An "exec" with expect > 0 must touch exactly that many rows, or the
-- whole call fails with SQLSTATE MC409. That backs the version checks on sessions and trades.
--
-- Returns one entry per statement: {"cols": [...], "rows": [[...], ...]} for a query,
-- the row count for an exec.
--
-- SECURITY: this runs arbitrary SQL. Only service_role may call it; anon and authenticated
-- cannot. The service-role key already has full access to the project, so this grants
-- nothing new to that key, and must never be exposed outside the server.

create or replace function public.mobiclues_sql(statements json, persist boolean default true)
returns json
language plpgsql
security invoker
set search_path = public, pg_temp
as $fn$
declare
	stmt json;
	sql_text text;
	params jsonb;
	expect integer;
	affected integer;
	result json;
	results json[] := '{}';
begin
	begin
		for stmt in select value from json_array_elements(statements)
		loop
			sql_text := stmt->>'sql';
			params := coalesce((stmt->'params')::jsonb, '[]'::jsonb);
			if stmt->>'kind' = 'query' then
				execute format(
					$q$
					with src as (
						-- The outer t keeps a row of nulls when the query is empty, so the
						-- column names still come back.
						select row_to_json(t) as j, t."__mc_ord" as o
						from (
							select q.*
							from (select 1) as d
							left join lateral (
								select s.*, row_number() over () as "__mc_ord" from (%s) as s
							) as q on true
						) as t
					)
					select json_build_object(
						'cols', (
							select coalesce(json_agg(e.key order by e.ord), '[]'::json)
							from (select j from src limit 1) as f,
								json_each(f.j) with ordinality as e(key, value, ord)
							where e.key <> '__mc_ord'
						),
						'rows', coalesce((
							select json_agg((
								select json_agg(e.value order by e.ord)
								from json_each(src.j) with ordinality as e(key, value, ord)
								where e.key <> '__mc_ord'
							) order by src.o)
							from src
							where src.o is not null
						), '[]'::json)
					)
					$q$,
					sql_text
				) using params into result;
				results := results || result;
			else
				execute sql_text using params;
				get diagnostics affected = row_count;
				expect := coalesce((stmt->>'expect')::integer, 0);
				if expect > 0 and affected <> expect then
					raise exception using
						errcode = 'MC409',
						message = 'stale write: expected ' || expect || ' row(s), changed ' || affected
							|| ' in ' || left(sql_text, 40);
				end if;
				results := results || to_json(affected);
			end if;
		end loop;
		if not persist then
			-- Undo this block's writes; the results gathered above are kept.
			raise exception using errcode = 'MCPK0';
		end if;
	exception
		when sqlstate 'MCPK0' then
			null;
	end;
	return array_to_json(results);
end
$fn$;

revoke all on function public.mobiclues_sql(json, boolean) from public;
revoke all on function public.mobiclues_sql(json, boolean) from anon, authenticated;
grant execute on function public.mobiclues_sql(json, boolean) to service_role;

-- service_role (Supabase's server role, which bypasses row level security) needs plain table
-- rights. Supabase usually grants these by default; this makes it explicit.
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
		execute format(
			'grant select, insert, update, delete on table public.%I to service_role', t
		);
	end loop;
end
$$;

-- Ask PostgREST to pick up the new function straight away.
notify pgrst, 'reload schema';
