-- Apply to an existing v4 application database with the backend stopped.
BEGIN;

DO $$
BEGIN
    IF (SELECT version FROM chat_schema_version WHERE singleton) IS DISTINCT FROM 4 THEN
        RAISE EXCEPTION 'Expected AgentPlatform v4 schema';
    END IF;
END $$;

ALTER TABLE runs ADD COLUMN IF NOT EXISTS model_id varchar(64) CHECK (model_id <> '');

COMMIT;
