-- Private Storage bucket for photos, fusion pictures, and admin artifact pictures.
--
-- The FastAPI server reads and writes it with the service-role key (SUPABASE_SERVICE_ROLE_KEY),
-- which bypasses Storage policies. No policies are added, so the anon and authenticated keys
-- cannot list, read, or upload anything. Phones get images only through the server's
-- /v1/items/{id}/image and /v1/artifacts/{id}/image routes, which check ownership.
--
-- Keys: <sha[0:2]>/<sha[2:4]>/<sha256>.jpg for photos and fusions, artifacts/<id>.jpg for artifacts.
-- The server's bucket name comes from MOBICLUES_STORAGE_BUCKET (default mobiclues-blobs).

do $$
begin
	if to_regclass('storage.buckets') is null then
		raise notice 'storage.buckets not found; skipping bucket creation (not a Supabase database)';
		return;
	end if;
	execute $sql$
		insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
		values ('mobiclues-blobs', 'mobiclues-blobs', false, 10485760, array['image/jpeg'])
		on conflict (id) do update
			set public = false,
				file_size_limit = excluded.file_size_limit,
				allowed_mime_types = excluded.allowed_mime_types
	$sql$;
end
$$;
