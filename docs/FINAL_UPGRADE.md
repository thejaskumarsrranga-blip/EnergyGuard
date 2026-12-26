# EnergyGuard 1.5.0 — final cumulative upgrade

## Deploy in place

This archive contains all releases, including the previous device and PWA upgrades. Use the existing repository's main branch and Render service. Back up or branch Neon before uploading. Existing readings, accounts, models, settings, alerts and device credentials remain intact. Startup runs both schema migrations under the existing advisory lock. Do not delete the database. The original administrator password continues to work with a blank username.

The web service start command in render.yaml increases Gunicorn to six threads to accommodate short SSE streams. If the existing Render service was configured manually, update its start command to:
```
python db.py && gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 6 --timeout 120 --access-logfile -
```
Keep the same DATABASE_URL, ADMIN_PASSWORD, SECRET_KEY and DEVICE_API_KEY. /health should return version 1.5.0. GitHub Actions runs real PostgreSQL integration against a disposable database. Existing migrations are additive; if reverting code, retain the tables, assess role/key enforcement before reopening access, and do not blindly downgrade production schema.

## Final requirements and how to test

| Requirement | Implementation / acceptance |
|---|---|
| 24-hour forecast | Analytics and Advanced intelligence use fitted SARIMA(1,0,0)(0,1,0)[24], conditional least squares, 168 consecutive completed hours minimum, recursive prediction and approximate residual intervals. Compare chronological 24-hour MAE/RMSE with previous-day baseline. |
| Explain anomalies | Anomaly details → Explain model score. Replace each feature individually with contextual reference and measure IF score change. This is sensitivity analysis, not SHAP or causal diagnosis. Current model explains historical readings approximately. |
| Incident grouping and recurrence | Advanced intelligence groups recent alerts from same room within 2 hours, flags same-local-hour repeats on different dates. |
| Standby / vampire | Latest sequence of ≥4 consecutive hours of nonzero ≤0.15 kWh; suspicion only. |
| Extra model benchmarks | Run benchmark, compare LOF, compact MLP autoencoder and IF ROC/PR curves, F1, ROC AUC and average precision on held-out synthetic and UCI measured background with injected anomalies. Training uses earlier 70%; actual faults are not labelled. |
| Feedback retraining | Review labels with resolved = confirmed and false alarm = normal. Train candidate on earlier 70%, retain artifact with date/window, evaluate on later labelled observations. Promote only with at least 3 positives and negatives and F1 ≥ current model. Existing baseline retraining is retained separately. |
| 3D anomaly pulse / room quick drawer | Overview: pulse flagged blocks, floor filter, clickable room card with actual and expected, latest reading and room status. Reduced motion supported. |
| Real-time | Short authenticated SSE connections with event IDs, native reconnect, 15 s existing polling fallback. Browser updates from one atomic snapshot. |
| Multi-floor / load breakdown | Overview floor slabs grouped by existing room metadata; 24-hour registered location energy breakdown and no fabricated appliance loads. Layout illustrative. |
| Ask EnergyGuard | Advanced intelligence read-only question panel grounded in selected source and live DB aggregates. Supports energy, cost, savings, alerts and MTTR with evidence endpoint paths; deterministic intent matching, no external LLM. |
| Notifications | Administration shows configuration and persistent outbox, pending/retry/sent/failed, opt-in browser push. New device alerts queue within same transaction. Simulation is dashboard-only; no provider messages for synthetic anomalies. |
| Slab / time-of-use billing | Campus operations: set ordered cumulative kWh slab limits and rates, final unlimited slab, 24 IST hourly multiplier values. Versioned tariff, per-meter monthly recorded readings, current tariff applied to entire displayed period. Rate is configurable estimate, no billing/tax/legal tariff claim. |
| Green leaderboard and savings | Ratio actual versus contextual expected for paired readings only; display recorded and compared hours; savings are positive comparative difference, no claim of actual avoided energy. |
| Roles / assignments / audit / MTTR | Administration create named admin, warden, viewer; passwords hashed. Admin manages accounts/tariffs/schedules/models, warden reviews and assigns, viewer reads and asks only (plus logout and browser subscription management). Legacy admin remains available. Alerts open and resolve tracked by DB trigger. Migrated historical alerts without reliable opening time excluded from MTTR. Scope is campus-wide, not tenant-specific. |
| Scheduled reports | Administration creates daily/weekly schedule and channel; first job per IST day/week stores snapshot and enqueues notification, unique per schedule/period. Pause/resume. History remains in DB. |

## External notifications and automatic jobs

No extra credentials are required for core app features. To enable delivery, obtain your own provider accounts, use recipient consent, and configure only desired channels in Render environment settings. Never commit tokens or share them in the chat.

| Channel | Render environment variables |
|---|---|
| Telegram | EG_TELEGRAM_TOKEN, EG_TELEGRAM_CHAT |
| Email (SMTP SSL) | EG_SMTP_HOST, EG_SMTP_PORT (optional, default 465), EG_SMTP_USER, EG_SMTP_PASSWORD, EG_EMAIL_TO, EG_EMAIL_FROM (optional) |
| WhatsApp Cloud API | EG_WHATSAPP_TOKEN, EG_WHATSAPP_PHONE_ID, EG_WHATSAPP_TO, EG_WHATSAPP_TEMPLATE (approved template with one body text parameter), EG_WHATSAPP_LANGUAGE (default en_US), EG_WHATSAPP_VERSION (set to provider-supported Graph API version) |
| Web Push | EG_VAPID_PUBLIC (base64url public key), EG_VAPID_PRIVATE (base64url private key or supported PEM path), EG_VAPID_SUBJECT (mailto: or HTTPS contact). Administration → Enable browser push, allow browser permission. Browser must support Push API and HTTPS. |

Set EG_JOB_KEY to a long random secret in Render, and the same value as GitHub repository Actions secret EG_JOB_KEY. Set Actions repository variable EG_REPLAY_URL to your Render HTTPS origin. The included EnergyGuard scheduled delivery workflow calls the authenticated job every five minutes (GitHub schedules may be delayed); run manually to check. For near-real-time external delivery and always-on scheduled reports, deploy an optional Render background worker with the same DB and provider variables, command `python scripts/notification_worker.py`. It checks the durable outbox every five seconds while online. Free web services may sleep and GitHub scheduled jobs are not guaranteed instant; provider fees, network, approved templates and browser permission affect delivery. Provider credentials are intentionally absent. The job uses row locks and uniqueness to avoid ordinary duplicate dispatch, but provider delivery is at-least-once under crash/timeout, not exactly-once. Unconfigured messages remain pending for later retry. For push, expired subscriptions can be removed via browser unsubscribe; delivery across multiple subscriptions can partially succeed.

## Online acceptance checklist

1. Verify GitHub CI and health on Render. Sign in with the original administrator, confirm earlier readings, notes, model data and device registry.
2. Verify Dashboard + 3D and anomaly center reflect a simulated spike; open explanation, run benchmark, forecast and candidate retraining.
3. Verify legacy and scoped hardware routes using docs/IOT_API.md; replay twice and confirm no duplicate reading. Use device/test data only.
4. Save a tariff version, compare bill calculations, create a warden and viewer. Sign in separately, verify warden review/assign and viewer mutation rejection.
5. Set up only the notification channels you want. Register a dedicated test device and generate a real device-source anomaly after training, or create a scheduled report as a controlled provider test. Run jobs and inspect delivery logs. Test consent and unsubscribe in a supported browser.
6. Check scheduled report histories, audit and MTTR with a newly opened/resolved alert. Redeploy and confirm persistence.

No physical hardware, live provider account, Render production instance, or production Neon database was accessed during this build. Local embedded SQL checks represent COPY with inserts; GitHub CI uses actual psycopg and PostgreSQL with COPY. Verify credentials and third-party behavior on deployment.
