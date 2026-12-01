# Privacy

The phone strips metadata and does a first face check. The server repeats the checks and does not trust the client's report.

Order on a capture, which is the order to cite in the report:

1. Decode the upload, enforce size, and re-encode to an sRGB JPEG with no EXIF, XMP, IPTC, or GPS.
2. YuNet, then local text recognition, then the shared personal-data patterns. A rejection stops here. The image is not written to disk and is not sent to a provider. The log keeps the hash, the reason code, and detector scores, never the extracted text and never the image bytes.
3. Only a photo that passed those checks is sent to the vision model. The model's own reading of visible text is a second personal-data check.

Development and production rows live in Supabase Postgres. Images use the private `mobiclues-blobs` bucket by default. The local purge command clears local blob storage when configured. Project data retention applies separately to Supabase rows and stored images. Logs are JSON lines with request, turn, and session ids.

Cloud calls should use a paid tier or a setting that excludes prompts from training. Check each provider's current data-use terms before a study. This note was written on 20 November 2026 and does not replace reading those terms on the day of the demo. The mock provider makes no network call.

Research rows start only after `POST /v1/consent`. Learners use Supabase Auth accounts that an admin creates (email and display name), plus a friend code.
