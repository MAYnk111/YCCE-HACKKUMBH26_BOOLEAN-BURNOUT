-- ============================================================================
-- Hackathon Demo Mode Toggle (Run in Supabase Dashboard -> SQL Editor)
-- Allows newly registered test doctors (verification_status = 'pending') to
-- appear in Patient Discovery and accept bookings without manual SQL approval.
-- Production verification triggers & RLS remain completely intact.
-- ============================================================================

insert into public.app_runtime_flags (key, enabled)
values ('demo_doctor_discovery', true)
on conflict (key) do update set enabled = true, updated_at = now();

-- To restore strict production verification at any time, run:
-- update public.app_runtime_flags
-- set enabled = false, updated_at = now()
-- where key = 'demo_doctor_discovery';
