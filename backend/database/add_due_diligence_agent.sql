-- Apply to an existing AgentPlatform v4 database with the backend stopped.
BEGIN;

DO $$
BEGIN
    IF (SELECT version FROM chat_schema_version WHERE singleton) IS DISTINCT FROM 4 THEN
        RAISE EXCEPTION 'Expected AgentPlatform v4 schema';
    END IF;
END $$;

INSERT INTO agents(agent_id, name, description)
VALUES ('due_diligence', '尽职调查助手', '通过会话核对公开或合成资料，生成带证据定位的尽调初筛底稿。')
ON CONFLICT (agent_id) DO NOTHING;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM agents
        WHERE agent_id = 'due_diligence'
          AND name = '尽职调查助手'
          AND description = '通过会话核对公开或合成资料，生成带证据定位的尽调初筛底稿。'
    ) THEN
        RAISE EXCEPTION 'Conflicting due_diligence catalog record';
    END IF;
END $$;

COMMIT;
