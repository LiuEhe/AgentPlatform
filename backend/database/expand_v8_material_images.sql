-- Apply once to an existing v8 deployment. No original files or rows are rewritten.
BEGIN;
SET LOCAL lock_timeout = '5s';
DO $$
BEGIN
    IF (SELECT version FROM public.chat_schema_version WHERE singleton) IS DISTINCT FROM 8 THEN
        RAISE EXCEPTION 'Expected schema v8';
    END IF;
END $$;
ALTER TABLE public.due_diligence_materials
    DROP CONSTRAINT due_diligence_materials_suffix_check,
    ADD CONSTRAINT due_diligence_materials_suffix_check
        CHECK (suffix IN ('docx','jpg','jpeg','png','pdf','xlsx'));
COMMIT;
