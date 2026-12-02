-- Apply to an existing AgentPlatform v4 database with the backend stopped.
BEGIN;

DO $$
BEGIN
    IF (SELECT version FROM chat_schema_version WHERE singleton) IS DISTINCT FROM 4 THEN
        RAISE EXCEPTION 'Expected AgentPlatform v4 schema';
    END IF;
END $$;

INSERT INTO agents(agent_id, name, description)
VALUES (
    'anti_money_laundering',
    '反洗钱报告助手',
    '核对交易流水及尽调材料，研判洗钱嫌疑并支持人工复核'
)
ON CONFLICT (agent_id) DO NOTHING;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM agents
        WHERE agent_id = 'anti_money_laundering'
          AND name = '反洗钱报告助手'
          AND description = '核对交易流水及尽调材料，研判洗钱嫌疑并支持人工复核'
    ) THEN
        RAISE EXCEPTION 'Conflicting anti_money_laundering catalog record';
    END IF;
END $$;

COMMIT;
