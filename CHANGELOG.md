# Changelog
## 1.1.0 — Commit 1/5: installable web app and reliability
- Installable PWA manifest, icons, safe public-static service worker and offline information page.
- Atomic repeatable-read state, shared reading IDs/timestamps and visible-page refresh across overview/rooms/live/alerts.
- Fixed expected kWh labels, anomaly CSV export with current source/severity/status filter, source hint and API usage docs.
- Bundled licensed 1,311-hour measured UCI reference and reproducible injection benchmark, comparison panel and sample download.
- Preserves existing schema, Neon readings, alerts, model payloads, settings and environment variables.
- Added Flask/ML/reference/PWA and UI regression tests; live acceptance still required.

## 1.0.0 — Initial cloud release candidate
- Flask + Gunicorn, Neon PostgreSQL persistence, GitHub Actions + Render deployment.
- Dark Template E digital twin in CSS 3D, responsive native JS UI, ten screens.
- Six simulated rooms/lab, historical dataset, contextual Isolation Forest, guard, severity, evaluation metrics, sensitivity.
- Simulation, review workflow, settings, CSV import/export, device-ready ingestion, browser print reports.
- Optional UCI evaluation script/workflow; data and results not bundled.
- ML tests and syntax checks executed; Flask/Neon deployment pending verification. No physical hardware tested.
