# Deploy the MobiClues API and release the mobile app

The release has two steps. First deploy the FastAPI server from GitHub to DigitalOcean App Platform. Once its public HTTPS address is available, use that address to build signed iOS and Android apps. Learners install the app, complete onboarding and sign in. The release operator handles the infrastructure checks.

## 1. Prepare the backing services

- **Supabase.** Apply any pending files in [supabase/migrations](../supabase/migrations/) to the intended project using its existing migration workflow. The current server expects revision `013`, the `mobiclues_sql` RPC and the private `mobiclues-blobs` bucket. At startup it compares the database revision with the Alembic head shipped in the release. [Supabase setup and migrations](supabase.md#apply-the-migrations)
- **Qdrant Cloud.** Use the cluster that holds the published History corpus. The API needs the cluster’s HTTPS endpoint and a database API key with collection read/write access for search and publication. When moving to a fresh environment, publish the corpus after the first deployment as described below. [History corpus setup](supabase.md#publish-the-history-corpus)

## 2. Configure the web service

In DigitalOcean, choose **Create → App Platform**, connect the repository and select the branch or tag to release. Edit the detected component on the **Resources** page and enter these settings. [DigitalOcean monorepo deployment](https://docs.digitalocean.com/products/app-platform/how-to/deploy-from-monorepo/) · [Web service settings](https://docs.digitalocean.com/products/app-platform/how-to/manage-services/)

| Setting | Value |
| --- | --- |
| Resource type | Web Service |
| Source directory | `server`, relative to the repository root |
| Build method | Python buildpack. The committed `.python-version` selects Python 3.12, and `pyproject.toml` and `uv.lock` select uv. |
| Public HTTP route | `/` |
| HTTP port | `8080` |
| Readiness check | HTTP `GET /healthz` on the service port. A 10-second timeout allows for the Supabase round trip. |

**Build command** — leave the custom Build Command field blank. With `server` as the source directory, the Python buildpack installs the dependencies from `uv.lock`. The [shared contracts](../server/contracts/) ship with the service, including the privacy patterns used during capture. [DigitalOcean Python buildpack](https://docs.digitalocean.com/products/app-platform/reference/buildpacks/python/) · [Build and run commands](https://docs.digitalocean.com/products/app-platform/how-to/build-run-commands/)

**Run command** — start Uvicorn from the component root.

```sh
sh -c 'exec python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT"'
```

App Platform sets `PORT` from the configured HTTP port. Uvicorn listens internally on `0.0.0.0:8080`. Phones use the public HTTPS origin on port 443. [DigitalOcean port reference](https://docs.digitalocean.com/products/app-platform/reference/app-spec/#services)

## 3. Set runtime environment variables

In the web service’s **Environment Variables**, select **Run Time** and enable **Encrypt** for the rows marked secret. The values below configure the repository’s OpenAI deployment. [Server environment template](../server/.env.example) · [DigitalOcean environment settings](https://docs.digitalocean.com/products/app-platform/how-to/manage-services/)

| Variable | Value | Secret |
| --- | --- | --- |
| `MOBICLUES_ENV` | `prod` | |
| `DATABASE_URL` | `supabase` (literal value selecting the Data API) | |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` | |
| `SUPABASE_SERVICE_ROLE_KEY` | Service-role key from that Supabase project | Yes |
| `MOBICLUES_BLOB_STORE` | `supabase` | |
| `MOBICLUES_STORAGE_BUCKET` | `mobiclues-blobs` | |
| `MOBICLUES_PROVIDERS` | `openai` | |
| `OPENAI_API_KEY` | Key with access to the text and image models in [default.toml](../server/config/default.toml) | Yes |
| `QDRANT_URL` | HTTPS cluster endpoint from Qdrant Cloud | |
| `QDRANT_API_KEY` | Qdrant database API key | Yes |

For a new project that needs its first admin, also set `MOBICLUES_ADMIN_EMAIL` and encrypted `MOBICLUES_ADMIN_PASSWORD`. The display name `MOBICLUES_ADMIN_NAME` is optional. For a Supabase project still using HS256, set encrypted `SUPABASE_JWT_SECRET`. Projects using asymmetric signing keys use the project's JWKS endpoint.

## 4. Deploy and verify the API as the release operator

With `MOBICLUES_PROVIDERS=openai`, [server configuration](../server/config/default.toml) selects GPT-5.6 Luna for photo descriptions, fusion text and tutoring, GPT-5.6 Terra for relevance scoring, and GPT Image 2 for rendering. Check for per-role provider overrides in the component environment. Redeploy the server after changing these assignments. The phone needs no model keys or rebuild for this change. See [model routing](adr/025-paper-model-routing.md).

1. Review the service configuration, choose **Create Resources** (or deploy the updated component), and open the build and deployment logs. The startup sequence checks the Supabase revision and verifies the configured provider model IDs.
2. Copy the public HTTPS origin from the app’s **Overview** page and run the checks below. Replace the example hostname with the one DigitalOcean assigned.

   ```sh
   API_URL='https://<your-app>.ondigitalocean.app'
   curl --fail-with-body "$API_URL/healthz"
   curl --fail-with-body "$API_URL/v1/meta"
   ```

   Expect HTTP 200 with `{"status":"ok","database":"ok","providers":"ok"}` from the first request. The second reports the curator as `text` and the renderer as `image`. Expect `gpt-5.6-luna` and `gpt-image-2`. Verify the tutor and scorer separately in new `ai_calls` rows after a probe and a scored photo. The health handler checks database connectivity and provider key presence. Verify Qdrant separately through a History retrieval turn. [Health and metadata handlers](../server/app/api/meta.py)

3. **For a new backing environment**, open the web service’s **Console** at the component root and run `python -m scripts.publish_history`. The importer publishes the three History targets to Supabase and Qdrant. An existing Supabase/Qdrant pair with these revisions already published can proceed directly to the app check. The first embedding operation on a fresh instance needs outbound access for the configured FastEmbed weights and sufficient memory to load them. [Corpus publication workflow](supabase.md#publish-the-history-corpus)

If deployment reports a schema mismatch, compare the revisions printed in the runtime log and apply the pending Supabase migration before redeploying. If readiness returns 503, inspect the `database` and `providers` fields to identify which dependency to check. If History is missing after a successful health check, confirm that the corpus was published against the Supabase project and Qdrant cluster configured on this service.

## 5. Build iOS and Android with the deployed URL

1. In `mobile/.env`, set the public values below. Use the exact HTTPS origin from DigitalOcean Overview, with no `/v1` suffix or internal port. Use the same Supabase project as the API. Keep forced mock mode disabled. The Supabase service-role key, OpenAI key and Qdrant key belong exclusively on the server. [Mobile environment template](../mobile/.env.example)

   ```dotenv
   EXPO_PUBLIC_API_URL=https://<your-app>.ondigitalocean.app
   EXPO_PUBLIC_SUPABASE_URL=https://<project-ref>.supabase.co
   EXPO_PUBLIC_SUPABASE_ANON_KEY=<public-anon-key>
   EXPO_PUBLIC_FORCE_MOCK=0
   ```

2. **One-time EAS setup.** From `mobile/`, sign in to the release team's Expo account and configure both platforms. The setup creates or updates `mobile/eas.json`. Once the CLI reports that the project is ready to build, continue to step 3. Since this app uses a dynamic Expo config, follow any CLI instruction to add the linked Expo project ID to the app config. Keep that project configuration in GitHub. Use the team's Apple and Android signing credentials for the production profile. [Expo build setup](https://docs.expo.dev/build/setup/) · [Expo monorepo instructions](https://docs.expo.dev/build-reference/build-with-monorepos/)

   ```sh
   cd mobile
   npx eas-cli@latest login
   npx eas-cli@latest build:configure --platform all
   ```

   **Windows login recovery.** If `login` stops with `Cannot find module './internal/re'` under npm’s `_npx` directory, use the following PowerShell commands from `mobile/`. They select a separate cache for this terminal and use the EAS CLI version verified to load the login command. Complete the Expo sign-in prompt, then continue with platform configuration in the same terminal.

   ```powershell
   $env:npm_config_cache = Join-Path $env:LOCALAPPDATA 'npm-cache-mobiclueseas'
   npx.cmd --yes eas-cli@27.11.0 login
   npx.cmd --yes eas-cli@27.11.0 build:configure --platform all
   ```

3. **Configure the cloud builder.** In the Expo project dashboard, open **Project settings → Environment variables** and set the same public values in the **production** environment. The local `.env` is Git-ignored. Set `build.production.environment` to `production` and `build.production.distribution` to `store` in `mobile/eas.json`. Expo embeds the values in the app bundle during the build. Changing the local file later has no effect on an installed binary. [Expo build environments](https://docs.expo.dev/eas/environment-variables/usage/) · [Expo public variables](https://docs.expo.dev/guides/environment-variables/)

4. **Build both releases** from `mobile/`. Distribute the signed iOS build through TestFlight or the App Store and the Android App Bundle through a Google Play testing or production track. [Expo store builds](https://docs.expo.dev/deploy/build-project/)

   ```sh
   npx --yes eas-cli@27.11.0 build --platform all --profile production
   ```

5. **Release acceptance.** On a fresh install of each signed build, complete onboarding and consent, sign in with a provisioned learner account, and start a History session. The app reads the bundled URL and connects automatically. Entering a server address, switching to live mode or tapping **Test connection** during this flow is a release issue for the operator to investigate. For upgrade testing, also check a device that previously used a development server. The current app retains saved connection preferences across upgrades, and its sign-in screen still exposes an optional **Server** link. [Connection defaults](../mobile/src/storage/prefs.ts) · [App startup](../mobile/src/state/app.tsx) · [Sign-in screen](../mobile/src/app/login.tsx)
