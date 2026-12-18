-- Run this query in Supabase Dashboard -> SQL Editor (as postgres/admin)
-- to approve your specific test doctor account after running cedalion_complete_setup.sql.
-- Replace 'doctor@example.com' with the exact email address of your doctor account.

update public.doctor_profiles dp
set verification_status = 'verified'
from public.profiles p
where dp.user_id = p.id
  and lower(p.email) = lower('doctor@example.com');

-- Optional: if the Auth user was originally created manually without role='doctor'
-- in user_metadata, promote that specific account safely as admin first:
--
-- update public.profiles
-- set role = 'doctor'
-- where lower(email) = lower('doctor@example.com');
--
-- insert into public.doctor_profiles (
--   user_id, full_name, specialization, qualifications,
--   medical_registration_number, verification_status
-- )
-- select id, full_name, 'General Physician', 'MBBS, MD',
--        'REG-' || left(id::text, 8), 'verified'
-- from public.profiles
-- where lower(email) = lower('doctor@example.com')
-- on conflict (user_id) do update set verification_status = 'verified';
