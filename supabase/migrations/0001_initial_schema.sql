-- ============================================================================
-- Cedalion Healthcare Platform - Initial PostgreSQL Schema
-- Run in Supabase SQL Editor or via `supabase db push`
-- ============================================================================

create extension if not exists "pgcrypto";

-- 1. Core Profiles (1:1 with auth.users)
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  role text not null check (role in ('patient', 'doctor')),
  full_name text not null,
  email text not null,
  phone text,
  avatar_path text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 2. Doctor Profiles (verification_status protected by trigger + RLS)
create table if not exists public.doctor_profiles (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  full_name text not null,
  specialization text not null,
  qualifications text not null,
  medical_registration_number text not null,
  experience_years integer not null default 0 check (experience_years >= 0),
  consultation_details text not null default '',
  consultation_fee numeric(10, 2) not null default 0,
  hospital text not null default 'Cedalion Tele-Clinic',
  languages text[] not null default array['English'],
  accessibility_support text[] not null default array['Live Captions', '3D Avatar'],
  avatar_path text,
  verification_status text not null default 'pending'
    check (verification_status in ('pending', 'verified', 'rejected')),
  is_accepting_consultations boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint doctor_reg_unique unique (medical_registration_number)
);

-- 3. Patient Profiles
create table if not exists public.patient_profiles (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  date_of_birth date,
  blood_group text not null default 'Unknown',
  allergies text[] not null default '{}',
  chronic_conditions text[] not null default '{}',
  accessibility_mode text not null default 'combined',
  high_contrast boolean not null default false,
  font_scale double precision not null default 1.0,
  reduced_motion boolean not null default false,
  haptic_alerts boolean not null default true,
  visual_flash_alerts boolean not null default true,
  live_captions_enabled boolean not null default true,
  avatar_speed double precision not null default 1.0,
  avatar_style text not null default 'clinicalGuide',
  sign_language_dialect text not null default 'ISL',
  consent_ai_captions boolean not null default true,
  consent_family_share boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 4. Doctor Availability Rules & Blocked Dates
create table if not exists public.doctor_availability (
  id uuid primary key default gen_random_uuid(),
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete cascade,
  day_of_week integer check (day_of_week between 0 and 6),
  start_time time,
  end_time time,
  slot_duration_minutes integer not null default 30 check (slot_duration_minutes in (15, 20, 30, 45, 60)),
  is_blocked boolean not null default false,
  blocked_date date,
  note text,
  created_at timestamptz not null default now(),
  constraint availability_time_valid check (
    (is_blocked = true and blocked_date is not null) or
    (is_blocked = false and day_of_week is not null and start_time is not null and end_time is not null and end_time > start_time)
  )
);

-- 5. Bookable Appointment Slots
create table if not exists public.appointment_slots (
  id uuid primary key default gen_random_uuid(),
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete cascade,
  starts_at timestamptz not null,
  ends_at timestamptz not null,
  duration_minutes integer not null default 30 check (duration_minutes in (15, 20, 30, 45, 60)),
  status text not null default 'available'
    check (status in ('available', 'booked', 'blocked', 'cancelled')),
  created_at timestamptz not null default now(),
  constraint slot_time_valid check (ends_at > starts_at),
  constraint unique_doctor_slot_start unique (doctor_id, starts_at)
);

-- 6. Appointments (unique slot_id prevents double booking at DB level)
create table if not exists public.appointments (
  id uuid primary key default gen_random_uuid(),
  slot_id uuid unique references public.appointment_slots(id) on delete set null,
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete cascade,
  patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  scheduled_start timestamptz not null,
  scheduled_end timestamptz not null,
  status text not null default 'pending'
    check (status in ('pending', 'confirmed', 'declined', 'completed', 'cancelled')),
  accessibility_mode text not null default 'Deaf + Speech',
  reason text,
  summary_notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 7. Call Sessions (persistent WebRTC call invitations & state)
create table if not exists public.call_sessions (
  id uuid primary key default gen_random_uuid(),
  appointment_id uuid references public.appointments(id) on delete set null,
  doctor_id uuid not null references public.profiles(id) on delete cascade,
  patient_id uuid not null references public.profiles(id) on delete cascade,
  initiator_id uuid not null references public.profiles(id) on delete cascade,
  channel_name text not null unique,
  status text not null default 'ringing'
    check (status in ('ringing', 'accepted', 'declined', 'active', 'ended', 'missed')),
  started_at timestamptz,
  ended_at timestamptz,
  ended_by uuid references public.profiles(id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 8. Notifications
create table if not exists public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  category text not null check (category in ('appointment', 'smart_memo', 'medication', 'doctor_access', 'call')),
  title text not null,
  body text not null,
  action_route text,
  metadata jsonb not null default '{}'::jsonb,
  is_read boolean not null default false,
  created_at timestamptz not null default now()
);

-- 9. Consultation Transcripts
create table if not exists public.consultation_transcripts (
  id uuid primary key default gen_random_uuid(),
  call_session_id uuid not null references public.call_sessions(id) on delete cascade,
  speaker_id uuid not null references public.profiles(id) on delete cascade,
  speaker_role text not null check (speaker_role in ('doctor', 'patient')),
  text text not null,
  translation_label text,
  confidence double precision not null default 1.0,
  is_confirmed_by_patient boolean not null default true,
  created_at timestamptz not null default now()
);

-- 10. Consultation Smart Memos / Care Board Tasks
create table if not exists public.consultation_memos (
  id uuid primary key default gen_random_uuid(),
  appointment_id uuid references public.appointments(id) on delete set null,
  call_session_id uuid references public.call_sessions(id) on delete set null,
  doctor_id uuid references public.doctor_profiles(user_id) on delete set null,
  patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  title text not null,
  description text not null,
  task_type text not null default 'doctor_instruction'
    check (task_type in ('medication', 'follow_up', 'lab_test', 'symptom_monitoring', 'upload_report', 'doctor_instruction')),
  column_status text not null default 'to_do'
    check (column_status in ('to_do', 'scheduled', 'completed')),
  source text not null default 'doctor_approved'
    check (source in ('doctor_approved', 'ai_extracted')),
  scheduled_time_label text,
  scheduled_slot_label text,
  due_date_label text,
  clinical_notes text,
  is_confirmed boolean not null default false,
  completed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 11. Medical Records Metadata (Files stored in private Supabase Storage buckets)
create table if not exists public.medical_records (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  uploaded_by uuid not null references public.profiles(id) on delete cascade,
  bucket_id text not null check (bucket_id in ('medical-documents', 'lab-reports', 'prescriptions')),
  storage_path text not null,
  file_name text not null,
  mime_type text not null,
  file_size_bytes bigint not null check (file_size_bytes > 0 and file_size_bytes <= 26214400),
  category text not null,
  summary text,
  created_at timestamptz not null default now()
);

-- 12. Consent-Based Medical Access Requests
create table if not exists public.medical_access_requests (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete cascade,
  status text not null default 'pending'
    check (status in ('pending', 'approved', 'revoked', 'declined')),
  scope_summary text not null default 'Medical records, pain logs & consented family history',
  expires_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint unique_patient_doctor_access unique (patient_id, doctor_id)
);

-- 13. Family Members
create table if not exists public.family_members (
  id uuid primary key default gen_random_uuid(),
  owner_patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  full_name text not null,
  relation text not null,
  generation integer not null check (generation between 0 and 4),
  age integer,
  blood_group text,
  reported_conditions text[] not null default '{}',
  condition_category text not null default 'none',
  consent_visible boolean not null default true,
  notes text,
  is_self boolean not null default false,
  created_at timestamptz not null default now()
);

-- 14. Family Relationships
create table if not exists public.family_relationships (
  id uuid primary key default gen_random_uuid(),
  owner_patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  parent_member_id uuid not null references public.family_members(id) on delete cascade,
  child_member_id uuid not null references public.family_members(id) on delete cascade,
  relationship_type text not null default 'parent_child',
  constraint unique_family_edge unique (parent_member_id, child_member_id)
);

-- 15. Reminders
create table if not exists public.reminders (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  memo_id uuid references public.consultation_memos(id) on delete set null,
  title text not null,
  schedule_time text not null,
  frequency text not null default 'daily',
  is_active boolean not null default true,
  last_confirmed_at timestamptz,
  created_at timestamptz not null default now()
);

-- 16. Emergency Contacts
create table if not exists public.emergency_contacts (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  name text not null,
  relation text not null,
  phone text not null,
  notify_on_sos boolean not null default true,
  created_at timestamptz not null default now()
);

-- 17. Pain Logs (Clinical symptom & pain map sync)
create table if not exists public.pain_logs (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  appointment_id uuid references public.appointments(id) on delete set null,
  region_id text not null,
  region_label text not null,
  body_side text not null,
  intensity integer not null check (intensity between 0 and 10),
  pain_type text not null,
  duration text not null,
  detected_by_camera boolean not null default false,
  created_at timestamptz not null default now()
);

-- Performance Indexes
create index if not exists idx_doctor_verified on public.doctor_profiles (verification_status, specialization);
create index if not exists idx_slots_doctor_start on public.appointment_slots (doctor_id, starts_at) where status = 'available';
create index if not exists idx_appointments_doctor on public.appointments (doctor_id, scheduled_start desc);
create index if not exists idx_appointments_patient on public.appointments (patient_id, scheduled_start desc);
create index if not exists idx_call_sessions_participants on public.call_sessions (doctor_id, patient_id, created_at desc);
create index if not exists idx_notifications_user on public.notifications (user_id, is_read, created_at desc);
create index if not exists idx_memos_patient on public.consultation_memos (patient_id, column_status);
create index if not exists idx_records_patient on public.medical_records (patient_id, created_at desc);
create index if not exists idx_access_doctor_patient on public.medical_access_requests (doctor_id, patient_id, status);
create index if not exists idx_pain_logs_patient on public.pain_logs (patient_id, created_at desc);

-- Updated-at trigger helper
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

drop trigger if exists trg_profiles_updated on public.profiles;
create trigger trg_profiles_updated before update on public.profiles
  for each row execute function public.set_updated_at();

drop trigger if exists trg_doctor_profiles_updated on public.doctor_profiles;
create trigger trg_doctor_profiles_updated before update on public.doctor_profiles
  for each row execute function public.set_updated_at();

drop trigger if exists trg_patient_profiles_updated on public.patient_profiles;
create trigger trg_patient_profiles_updated before update on public.patient_profiles
  for each row execute function public.set_updated_at();

drop trigger if exists trg_appointments_updated on public.appointments;
create trigger trg_appointments_updated before update on public.appointments
  for each row execute function public.set_updated_at();

drop trigger if exists trg_call_sessions_updated on public.call_sessions;
create trigger trg_call_sessions_updated before update on public.call_sessions
  for each row execute function public.set_updated_at();

drop trigger if exists trg_memos_updated on public.consultation_memos;
create trigger trg_memos_updated before update on public.consultation_memos
  for each row execute function public.set_updated_at();

drop trigger if exists trg_access_requests_updated on public.medical_access_requests;
create trigger trg_access_requests_updated before update on public.medical_access_requests
  for each row execute function public.set_updated_at();
