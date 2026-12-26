SQL="""
CREATE TABLE IF NOT EXISTS eg_users(id BIGSERIAL PRIMARY KEY,username TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('admin','warden','viewer')),enabled BOOLEAN NOT NULL DEFAULT TRUE);
CREATE TABLE IF NOT EXISTS eg_ops_audit(id BIGSERIAL PRIMARY KEY,actor TEXT NOT NULL,action TEXT NOT NULL,detail JSONB NOT NULL DEFAULT '{}'::jsonb,created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS eg_assignments(alert_id BIGINT PRIMARY KEY REFERENCES eg_alerts(id),assignee BIGINT REFERENCES eg_users(id),opened_at TIMESTAMPTZ NOT NULL DEFAULT now(),resolved_at TIMESTAMPTZ,tracked BOOLEAN NOT NULL DEFAULT TRUE);
ALTER TABLE eg_assignments ADD COLUMN IF NOT EXISTS tracked BOOLEAN NOT NULL DEFAULT TRUE;
CREATE TABLE IF NOT EXISTS eg_model_versions(id BIGSERIAL PRIMARY KEY,room_id TEXT REFERENCES eg_rooms(id),created_at TIMESTAMPTZ DEFAULT now(),payload BYTEA NOT NULL,metrics JSONB NOT NULL,promoted BOOLEAN NOT NULL,train_start TIMESTAMPTZ,train_end TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS eg_tariff_versions(id BIGSERIAL PRIMARY KEY,config JSONB NOT NULL,created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS eg_events(id BIGSERIAL PRIMARY KEY,kind TEXT NOT NULL,object_id BIGINT NOT NULL,created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS eg_outbox(id BIGSERIAL PRIMARY KEY,event_key TEXT NOT NULL,channel TEXT NOT NULL,message TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,next_at TIMESTAMPTZ DEFAULT now(),error TEXT,UNIQUE(event_key,channel));
CREATE TABLE IF NOT EXISTS eg_push_subscriptions(id BIGSERIAL PRIMARY KEY,actor TEXT NOT NULL,endpoint TEXT UNIQUE NOT NULL,subscription JSONB NOT NULL);
CREATE TABLE IF NOT EXISTS eg_report_schedules(id BIGSERIAL PRIMARY KEY,name TEXT NOT NULL,scope TEXT NOT NULL CHECK(scope IN ('simulation','device')),cadence TEXT NOT NULL CHECK(cadence IN ('daily','weekly')),channel TEXT NOT NULL CHECK(channel IN ('email','telegram','whatsapp','push')),enabled BOOLEAN NOT NULL DEFAULT TRUE);
CREATE TABLE IF NOT EXISTS eg_report_runs(id BIGSERIAL PRIMARY KEY,schedule_id BIGINT NOT NULL REFERENCES eg_report_schedules(id),period_key TEXT NOT NULL,report JSONB NOT NULL,created_at TIMESTAMPTZ DEFAULT now(),UNIQUE(schedule_id,period_key));
CREATE OR REPLACE FUNCTION eg_emit_event() RETURNS trigger AS $$
BEGIN
 INSERT INTO eg_events(kind,object_id) VALUES(TG_TABLE_NAME,NEW.id);
 RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS eg_reading_event ON eg_readings;
CREATE TRIGGER eg_reading_event AFTER INSERT ON eg_readings FOR EACH ROW EXECUTE FUNCTION eg_emit_event();
DROP TRIGGER IF EXISTS eg_alert_event ON eg_alerts;
CREATE TRIGGER eg_alert_event AFTER INSERT OR UPDATE ON eg_alerts FOR EACH ROW EXECUTE FUNCTION eg_emit_event();
CREATE OR REPLACE FUNCTION eg_alert_open() RETURNS trigger AS $$
BEGIN
 INSERT INTO eg_assignments(alert_id,opened_at,resolved_at) VALUES(NEW.id,now(),CASE WHEN NEW.status='resolved' THEN now() ELSE NULL END)
 ON CONFLICT(alert_id) DO UPDATE SET resolved_at=CASE WHEN NEW.status='resolved' THEN COALESCE(eg_assignments.resolved_at,now()) ELSE NULL END;
 IF TG_OP='INSERT' AND EXISTS(SELECT 1 FROM eg_readings WHERE id=NEW.reading_id AND source='device') THEN
 INSERT INTO eg_outbox(event_key,channel,message) SELECT 'alert:'||NEW.id,ch,'EnergyGuard · '||r.room_id||': '||NEW.message FROM eg_readings r CROSS JOIN (VALUES ('telegram'),('email'),('whatsapp'),('push')) AS channels(ch) WHERE r.id=NEW.reading_id ON CONFLICT DO NOTHING;
 END IF;
 RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS eg_alert_assignment ON eg_alerts;
CREATE TRIGGER eg_alert_assignment AFTER INSERT OR UPDATE ON eg_alerts FOR EACH ROW EXECUTE FUNCTION eg_alert_open();
"""
def migrate_final(c):
    c.execute(SQL)
    c.execute("INSERT INTO eg_assignments(alert_id,opened_at,resolved_at,tracked) SELECT id,COALESCE(reviewed_at,now()),CASE WHEN status='resolved' THEN reviewed_at ELSE NULL END,FALSE FROM eg_alerts ON CONFLICT DO NOTHING")
    c.execute('INSERT INTO eg_schema_versions(version) VALUES(5) ON CONFLICT DO NOTHING')
