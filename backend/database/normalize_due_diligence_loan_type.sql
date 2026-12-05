-- Apply with the application stopped to a backed-up v6 database.
BEGIN;

DO $$
BEGIN
    IF (SELECT version FROM chat_schema_version WHERE singleton) IS DISTINCT FROM 6 THEN
        RAISE EXCEPTION 'Expected AgentPlatform schema version 6';
    END IF;
END
$$;

UPDATE due_diligence_cases
SET loan_type = '流动资金贷款',
    create_input = jsonb_set(create_input, '{loan_type}', to_jsonb('流动资金贷款'::text))
WHERE phase <> 'archived'
  AND (loan_type IS DISTINCT FROM '流动资金贷款'
       OR create_input->>'loan_type' IS DISTINCT FROM '流动资金贷款');

COMMIT;
