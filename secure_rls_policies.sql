-- Row Level Security for every table the app uses.
-- Run this last, in the Supabase SQL editor. It is safe to run more than once.
--
-- It DROPS all existing policies on these tables first. Postgres allows a
-- request if any one policy allows it, so a leftover loose policy would
-- cancel out the stricter ones below.
--
-- Policies check the user_role claim that auth0_jwt_handler.py puts in the
-- token. The email scheduler uses the service role key, which bypasses RLS.

BEGIN;

CREATE OR REPLACE FUNCTION public.app_user_role()
RETURNS TEXT AS $$
    SELECT auth.jwt() ->> 'user_role';
$$ LANGUAGE sql STABLE;

DO $$
DECLARE
    tbl TEXT;
    pol RECORD;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'patients', 'appointments', 'treatments', 'payments', 'general_notes',
        'assessment', 'settings', 'email_schedules', 'email_schedule_logs',
        'patients_log', 'appointments_log', 'general_notes_log'
    ] LOOP
        IF to_regclass('public.' || tbl) IS NULL THEN
            RAISE WARNING 'Table % not found, skipped. Run this again after creating it.', tbl;
            CONTINUE;
        END IF;

        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', tbl);
        FOR pol IN SELECT policyname FROM pg_policies
                   WHERE schemaname = 'public' AND tablename = tbl LOOP
            EXECUTE format('DROP POLICY %I ON public.%I', pol.policyname, tbl);
        END LOOP;

        IF tbl IN ('patients', 'appointments', 'treatments', 'payments',
                   'general_notes', 'assessment') THEN
            EXECUTE format(
                'CREATE POLICY "Staff and admins have full access" ON public.%I
                 FOR ALL TO authenticated
                 USING (public.app_user_role() IN (''admin'', ''staff''))
                 WITH CHECK (public.app_user_role() IN (''admin'', ''staff''))', tbl);

        ELSIF tbl = 'settings' THEN
            EXECUTE format(
                'CREATE POLICY "Staff and admins can read" ON public.%I
                 FOR SELECT TO authenticated
                 USING (public.app_user_role() IN (''admin'', ''staff''))', tbl);
            EXECUTE format(
                'CREATE POLICY "Admins have full access" ON public.%I
                 FOR ALL TO authenticated
                 USING (public.app_user_role() = ''admin'')
                 WITH CHECK (public.app_user_role() = ''admin'')', tbl);

        ELSIF tbl = 'email_schedules' THEN
            EXECUTE format(
                'CREATE POLICY "Admins have full access" ON public.%I
                 FOR ALL TO authenticated
                 USING (public.app_user_role() = ''admin'')
                 WITH CHECK (public.app_user_role() = ''admin'')', tbl);

        ELSE
            EXECUTE format(
                'CREATE POLICY "Admins can read" ON public.%I
                 FOR SELECT TO authenticated
                 USING (public.app_user_role() = ''admin'')', tbl);
            -- The audit triggers run as the signed-in user, so they need INSERT.
            IF tbl <> 'email_schedule_logs' THEN
                EXECUTE format(
                    'CREATE POLICY "Audit triggers can insert" ON public.%I
                     FOR INSERT TO authenticated
                     WITH CHECK (public.app_user_role() IN (''admin'', ''staff''))', tbl);
            END IF;
        END IF;
    END LOOP;
END $$;

COMMIT;
