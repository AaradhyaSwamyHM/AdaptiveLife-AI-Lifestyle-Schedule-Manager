-- Optional Demo Seed Helper for Supabase PostgreSQL
-- NOTE: Replace :demo_user_id with a real UUID from auth.users after signing up.
-- This file is NOT executed automatically in production; it is for local demo/testing only.

-- Example availability windows (Monday=0 .. Sunday=6, 07:00-22:00)
-- INSERT INTO public.availability_windows (user_id, weekday, start_time, end_time, is_available, label)
-- VALUES
--   ('00000000-0000-0000-0000-000000000000', 0, '07:00', '22:00', TRUE, 'Weekday Study & Work'),
--   ('00000000-0000-0000-0000-000000000000', 1, '07:00', '22:00', TRUE, 'Weekday Study & Work');
