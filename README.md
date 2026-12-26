# Upgrade v1.1.0 (commit 1/5) — existing Render service

**Already deployed v1.0?** Do not create a new service or database. Extract the new ZIP and replace/merge the complete repository contents at root, including hidden .github files. Commit to main. Keep your existing Render build/start commands and environment variables unchanged. No schema migration, reseed, or secret rotation is needed; existing Neon records are preserved. Check GitHub Actions, then Render deployment logs and the live /health response (version 1.1.0).

- On Chrome/Edge desktop or Android, click Install app or the browser's install command; on iOS Safari, Share → Add to Home Screen. Render HTTPS is required. When disconnected, only a public offline information screen is available and no account/reading data is cached. This is not a native APK.
- Overview, Room intelligence, Live monitoring and Anomaly center refresh every 15 seconds while visible, using one repeatable-read database snapshot per refresh. A shared location selector and timestamps identify identical latest readings. No refresh interrupts a 3D drag or open details dialog.
- Anomaly center has direct CSV export respecting source and severity/status filter. Expected columns show kWh. Dataset & devices includes copied cURL/Python snippets, response status codes and an actual preloaded UCI sample. AI model center shows the synthetic and UCI metrics side by side. UCI reference can be downloaded but is not a live device source.
- UCI reference files are versioned source artifacts, no startup network download. Source sample is measured, evaluation labels are synthetic spikes; do not compare results as equivalent populations or claim real faults. See data/UCI_ATTRIBUTION.md. Reproduce with `python scripts/prepare_uci_sample.py <official-zip>` in CI/development. No local testing is required from the user.
- Full five-release plan and gates: docs/RELEASE_ROADMAP.md. Do not deploy v1.2 until v1.1 acceptance.

# EnergyGuard · Digital Twin Intelligence

VTU BCS586 mini project — Intelligent Electricity Usage Monitoring and Anomaly Detection. Version 1.1.0, commit 1 of five cumulative upgrades. Flask + HTML/CSS/vanilla JS + Neon PostgreSQL. No Node.js build, no local setup, no SQLite. The 3D campus model is an illustrative CSS 3D visualization, not a surveyed building model.

## Deploy online only (GitHub → Render → Neon)

1. Create a **new dedicated Neon project/database** at https://console.neon.tech/. Open Connect, copy the PostgreSQL connection string (direct endpoint recommended for first seed; pooled is also intended to work). Keep its password private. Do not put it in GitHub or chat.
2. Extract the ZIP. Upload the **contents** of `EnergyGuard/` to a new GitHub repository. `app.py`, `db.py`, `requirements.txt`, `render.yaml`, `templates/` and `static/` must be at repository root. Include `.github/`, `.gitignore` and `.python-version`; use GitHub Desktop if browser upload omits hidden files. Commit to `main`.
3. In GitHub **Actions → EnergyGuard checks**, confirm the integration test job is green. It creates a disposable PostgreSQL instance; it does not touch Neon. If red, send the failing step log (redact secrets) before relying on the release.
4. In Render (https://dashboard.render.com/), choose New → Blueprint, connect the GitHub repo, select `main`, then apply. `render.yaml` defines a free Python web service. Supply the requested values:

   | Key | Value |
   | --- | --- |
   | `DATABASE_URL` | Full Neon connection string (includes `sslmode=require` or stronger). |
   | `ADMIN_PASSWORD` | Your own strong password for the website login. |
   | `DEVICE_API_KEY` | A different random secret (only required to use device API; use a random secret even for demo). |
   | `SECRET_KEY` | Blueprint generates this automatically. |

   If you create a **Web Service manually** instead, use Python runtime, repo root, free plan, build command `pip install -r requirements.txt`, start command `python db.py && gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 2 --timeout 120 --access-logfile -`, health check `/health`, auto-deploy On Commit. Set all three secret variables above **and** a separate stable random `SECRET_KEY`; set `PYTHON_VERSION=3.12.12`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`. Keep secrets stable between deploys.
5. The initial start automatically creates the `eg_*` tables, seeds six locations with 8,640 historical readings, fits six models and evaluates them. It uses a single transaction and database advisory lock. Subsequent starts do not reseed or delete data. First initialization can take longer than normal startup; inspect Render logs. Health endpoint returns `{"status":"ok","version":"1.1.0"}` when the database is reachable.
6. Open the Render URL and sign in using `ADMIN_PASSWORD`. There is no username or signup; this is a single-admin mini-project. Render free tier may sleep after inactivity. Open the site before review; retain a backup recording. See https://render.com/docs/deploy-flask and https://render.com/docs/free.

### Online acceptance checklist

- [ ] `/health` responds OK and login accepts configured password.
- [ ] Overview shows six simulated locations and historical charts; rotate/zoom the 3D blocks and select Room 204.
- [ ] Simulation Lab: target Room 204, select 8× or 12×, inject a spike. Observe actual model outcome, then open Overview / Anomaly Center. A spike is scored rather than forcibly marked anomalous.
- [ ] Mark an alert reviewed and add a note; refresh and check it persists.
- [ ] Change tariff in Settings; Analytics and Overview should recalculate estimated cost. Change contamination only if desired and retrain for new readings.
- [ ] Model Center shows measured synthetic evaluation, confusion matrix and contamination sensitivity; CSV exports contain actual stored rows.
- [ ] Register a separate device location and try `docs/example-device.csv` if desired. It is a three-row example, insufficient for training. Select Device / CSV to view it. Do not mix physical readings with simulated room IDs.
- [ ] Trigger a redeploy; verify the reviewed alert, settings and new readings are still present. Do not reset or delete the Neon database.

### Features

Ten screens: Overview, Room intelligence, Live monitoring, Anomaly center, Energy analytics, AI model center, Simulation lab, Dataset & devices, Reports, Settings. Responsive dark theme; CSS perspective/3D selectable room blocks; zoom and rotation; alert status color; actual/expected charts; heatmaps; cost and carbon estimates; profile forecast; CSV exports; browser print-to-PDF report; single-admin session and CSRF for mutating API requests. No third-party frontend CDN or remote fonts required.

Synthetic history is 60 days × 24 hours × 6 locations. Time features/display are Indian Standard Time. Virtual simulation time advances independently of wall clock; automatic simulation runs in the open browser tab and stops on navigation. Initial model training uses the earliest 70% of history; injected labels are held out. Contextual baseline is median per hour/weekend; model features include usage, hour, weekend, deviation, ratio and trailing six readings. Positive anomaly score and configurable ratio guard are both required. High >=5×, medium >=3×, low otherwise. Explanations describe observed excess, not diagnosed causes or model feature attribution. The Z-score baseline is one-sided (high consumption); raw IF uses consumption alone. Model comparison uses 200 trees for contextual and 100 for raw/sensitivity, as documented in `ml.py`.

Actual initial results depend on seed date; do not copy the historical report's F1 or claim real-world accuracy. The generated synthetic test includes large spikes, so near-perfect scores are possible and not evidence of real fault detection. A dedicated optional GitHub Actions workflow downloads official UCI household data and evaluates injected anomalies separately. It must be run and its artifact inspected before citing results. The bundled 1,311-hour UCI reference sample and computed evaluation are now included in data/; the optional full-dataset workflow remains available. No LSTM, email/SMS, physical sensor firmware or real hardware validation in this release. No automatic appliance diagnosis, billing integration, or actual campus mapping. Cost ₹7/kWh and carbon 0.71 kg/kWh are editable illustrative defaults, not verified tariffs/emissions. Forecast is a historical profile, not a trained forecast model. The budget is per selected room and reflects recorded data in its latest month, up to 30 days; no full billing reconciliation. Reports use browser print-to-PDF, not a server-side PDF generator.

### Device integration

Register a location from Dataset & devices; then use `POST /api/readings` with `X-Device-Key: <secret>` and JSON `{"room_id":"METER01","ts":"2026-11-28T08:00:00+05:30","kwh":0.42}`. Use an hourly interval kWh value. Timestamp offset required; align to hourly boundaries in source time or IST. Data must be chronological; duplicate/out-of-order values rejected, no auto-backfill, device/CSV data not part of simulation. For device training, collect/import at least 168 hourly readings (prefer several weeks, avoid gaps), then click Train. New data before training is stored with null expected/score. Training doesn't retroactively classify history. Device data has no anomaly ground-truth label. CSV max 2,000 rows / 2 MB, headers `ts,kwh`. Missing hours are not interpolated; rolling features refer to previous observed readings. Model training and status survive restarts in PostgreSQL. Shared device key suitable for a supervised demo, not multi-tenant production. Do not attempt mains wiring without a qualified person.

### Repository maintenance

The `eg_` table prefix isolates this project; use a dedicated database. No startup DROP/TRUNCATE. Future schema changes require explicit migrations. Never accept untrusted serialized model files or allow untrusted users to write the DB: stored model payloads are internally generated Python pickles, and package upgrades may require deliberate model rebuild/migration. No credentials in ZIP. Keep Render credentials in dashboard; do not send secrets. This version uses a single admin login; no MFA, per-user roles, advanced rate limiting or production security audit. Avoid public sharing of real household data.

### Verification status

Release 1 local checks include ML tests, Flask route tests, deterministic UCI reproduction and JavaScript DOM smoke checks. The environment cannot launch a local PostgreSQL service or Chromium, so **full real-PostgreSQL CI, visual browser rendering and live Render/Neon are not independently verified here**. The GitHub Actions pipeline tests real PostgreSQL, login, CSRF, idempotent seeding, simulation, alert review, settings, ingestion, import and training. Verify Actions and Render logs. See `docs/PROJECT_PLAN.md` and `CHANGELOG.md`.
