-- ============================================================================
-- Cedalion Complete Idempotent Supabase Setup (Single-Run SQL Editor Script)
-- Matches all Flutter models, queries, joins, RPCs, Realtime & Storage buckets.
-- Safe to run on an empty public schema or re-run idempotently.
-- ============================================================================

create extension if not exists "pgcrypto";

-- ============================================================================
-- 1. TABLES
-- ============================================================================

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

-- Note: patient_id references public.profiles(id) so PostgREST FK hint
-- `patient:profiles!appointments_patient_id_fkey(full_name, phone)` resolves cleanly.
create table if not exists public.appointments (
  id uuid primary key default gen_random_uuid(),
  slot_id uuid unique references public.appointment_slots(id) on delete set null,
  doctor_id uuid not null references public.doctor_profiles(user_id) on delete cascade,
  patient_id uuid not null references public.profiles(id) on delete cascade,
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

create table if not exists public.family_relationships (
  id uuid primary key default gen_random_uuid(),
  owner_patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  parent_member_id uuid not null references public.family_members(id) on delete cascade,
  child_member_id uuid not null references public.family_members(id) on delete cascade,
  relationship_type text not null default 'parent_child',
  constraint unique_family_edge unique (parent_member_id, child_member_id)
);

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

create table if not exists public.emergency_contacts (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references public.patient_profiles(user_id) on delete cascade,
  name text not null,
  relation text not null,
  phone text not null,
  notify_on_sos boolean not null default true,
  created_at timestamptz not null default now()
);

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

-- ============================================================================
-- 2. INDEXES & PUBLIC VERIFIED DOCTOR VIEW
-- ============================================================================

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

-- Runtime flags (admin-only controlled; defaults to strict production verification)
create table if not exists public.app_runtime_flags (
  key text primary key,
  enabled boolean not null default false,
  updated_at timestamptz not null default now()
);

insert into public.app_runtime_flags (key, enabled)
values ('demo_doctor_discovery', false)
on conflict (key) do nothing;

alter table public.app_runtime_flags enable row level security;

drop policy if exists "Authenticated users read runtime flags" on public.app_runtime_flags;
create policy "Authenticated users read runtime flags"
  on public.app_runtime_flags for select
  to authenticated
  using (true);

create or replace function public.is_hackathon_demo_mode()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select coalesce(
    (select enabled from public.app_runtime_flags where key = 'demo_doctor_discovery'),
    false
  );
$$;

create or replace view public.public_verified_doctors as
select
  dp.user_id,
  dp.full_name,
  dp.specialization,
  dp.qualifications,
  dp.experience_years,
  dp.consultation_details,
  dp.consultation_fee,
  dp.hospital,
  dp.languages,
  dp.accessibility_support,
  dp.avatar_path,
  dp.is_accepting_consultations
from public.doctor_profiles dp
where dp.verification_status = 'verified'
   or public.is_hackathon_demo_mode();

grant select on public.public_verified_doctors to authenticated;

-- ============================================================================
-- 3. TRIGGERS & SECURITY GUARDS
-- ============================================================================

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

create or replace function public.prevent_role_escalation()
returns trigger
language plpgsql
as $$
begin
  if auth.role() = 'authenticated' and new.role <> old.role then
    raise exception 'Role changes are prohibited after registration.';
  end if;
  return new;
end;
$$;

drop trigger if exists trg_prevent_role_change on public.profiles;
create trigger trg_prevent_role_change
  before update on public.profiles
  for each row execute function public.prevent_role_escalation();

create or replace function public.prevent_doctor_self_verification()
returns trigger
language plpgsql
as $$
begin
  if auth.role() = 'authenticated' then
    if tg_op = 'INSERT' then
      new.verification_status := 'pending';
    elsif new.verification_status <> old.verification_status then
      raise exception 'Doctor verification status can only be changed by an administrator.';
    end if;
  end if;
  return new;
end;
$$;

drop trigger if exists trg_prevent_doctor_self_verify_insert on public.doctor_profiles;
create trigger trg_prevent_doctor_self_verify_insert
  before insert on public.doctor_profiles
  for each row execute function public.prevent_doctor_self_verification();

drop trigger if exists trg_prevent_doctor_self_verify on public.doctor_profiles;
create trigger trg_prevent_doctor_self_verify
  before update on public.doctor_profiles
  for each row execute function public.prevent_doctor_self_verification();

-- Auth signup trigger (forces pending doctor verification)
create or replace function public.handle_new_auth_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  v_role text;
  v_name text;
  v_phone text;
  v_dob date;
  v_exp int := 0;
  v_reg_no text;
begin
  v_role := coalesce(new.raw_user_meta_data ->> 'role', 'patient');
  if v_role not in ('patient', 'doctor') then
    v_role := 'patient';
  end if;

  v_name := coalesce(nullif(trim(new.raw_user_meta_data ->> 'full_name'), ''), split_part(coalesce(new.email, 'user'), '@', 1));
  v_phone := nullif(trim(new.raw_user_meta_data ->> 'phone'), '');

  insert into public.profiles (id, role, full_name, email, phone, avatar_path)
  values (
    new.id,
    v_role,
    v_name,
    coalesce(new.email, ''),
    v_phone,
    new.raw_user_meta_data ->> 'avatar_path'
  )
  on conflict (id) do nothing;

  if v_role = 'doctor' then
    begin
      v_exp := coalesce(nullif(trim(new.raw_user_meta_data ->> 'experience_years'), '')::int, 0);
    exception when others then
      v_exp := 0;
    end;

    v_reg_no := coalesce(nullif(trim(new.raw_user_meta_data ->> 'medical_registration_number'), ''), 'PENDING-' || left(new.id::text, 8));
    if exists (select 1 from public.doctor_profiles where medical_registration_number = v_reg_no) then
      v_reg_no := v_reg_no || '-' || left(new.id::text, 6);
    end if;

    insert into public.doctor_profiles (
      user_id,
      full_name,
      specialization,
      qualifications,
      medical_registration_number,
      experience_years,
      consultation_details,
      avatar_path,
      verification_status
    )
    values (
      new.id,
      v_name,
      coalesce(nullif(trim(new.raw_user_meta_data ->> 'specialization'), ''), 'General Physician'),
      coalesce(nullif(trim(new.raw_user_meta_data ->> 'qualifications'), ''), 'MBBS'),
      v_reg_no,
      greatest(0, v_exp),
      coalesce(new.raw_user_meta_data ->> 'consultation_details', ''),
      new.raw_user_meta_data ->> 'avatar_path',
      'pending'
    )
    on conflict (user_id) do nothing;
  else
    begin
      v_dob := nullif(trim(new.raw_user_meta_data ->> 'date_of_birth'), '')::date;
    exception when others then
      v_dob := null;
    end;

    insert into public.patient_profiles (
      user_id,
      date_of_birth,
      accessibility_mode
    )
    values (
      new.id,
      v_dob,
      coalesce(nullif(trim(new.raw_user_meta_data ->> 'accessibility_mode'), ''), 'combined')
    )
    on conflict (user_id) do nothing;

    insert into public.family_members (
      owner_patient_id,
      full_name,
      relation,
      generation,
      consent_visible,
      is_self
    )
    values (
      new.id,
      v_name,
      'You',
      2,
      true,
      true
    );
  end if;

  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_auth_user();

-- ============================================================================
-- 4. RLS HELPER PREDICATES & ATOMIC BOOKING RPCs
-- ============================================================================

create or replace function public.has_care_relationship(p_doctor_id uuid, p_patient_id uuid)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.appointments a
    where a.doctor_id = p_doctor_id
      and a.patient_id = p_patient_id
      and a.status in ('pending', 'confirmed', 'completed')
  );
$$;

create or replace function public.has_approved_record_access(p_doctor_id uuid, p_patient_id uuid)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.medical_access_requests r
    where r.doctor_id = p_doctor_id
      and r.patient_id = p_patient_id
      and r.status = 'approved'
      and (r.expires_at is null or r.expires_at > now())
  );
$$;

create or replace function public.book_appointment_slot(
  p_slot_id uuid,
  p_accessibility_mode text default 'Deaf + Speech',
  p_reason text default null
)
returns uuid
language plpgsql
security definer
set search_path = public
as $$
declare
  v_patient_id uuid := auth.uid();
  v_slot public.appointment_slots%rowtype;
  v_doctor_verified boolean;
  v_appointment_id uuid;
  v_patient_name text;
begin
  if v_patient_id is null then
    raise exception 'Authentication required';
  end if;

  if not exists (select 1 from public.patient_profiles where user_id = v_patient_id) then
    raise exception 'Only registered patient accounts can book slots.';
  end if;

  select * into v_slot
  from public.appointment_slots
  where id = p_slot_id
  for update;

  if not found then
    raise exception 'Appointment slot not found.';
  end if;

  if v_slot.status <> 'available' then
    raise exception 'This appointment slot is no longer available.';
  end if;

  if v_slot.starts_at <= now() then
    raise exception 'Cannot book a past appointment slot.';
  end if;

  select ((verification_status = 'verified' or public.is_hackathon_demo_mode()) and is_accepting_consultations)
  into v_doctor_verified
  from public.doctor_profiles
  where user_id = v_slot.doctor_id;

  if not coalesce(v_doctor_verified, false) then
    raise exception 'Doctor account is not currently verified or accepting bookings.';
  end if;

  update public.appointment_slots
  set status = 'booked'
  where id = v_slot.id;

  insert into public.appointments (
    slot_id,
    doctor_id,
    patient_id,
    scheduled_start,
    scheduled_end,
    status,
    accessibility_mode,
    reason
  )
  values (
    v_slot.id,
    v_slot.doctor_id,
    v_patient_id,
    v_slot.starts_at,
    v_slot.ends_at,
    'pending',
    coalesce(nullif(p_accessibility_mode, ''), 'Deaf + Speech'),
    p_reason
  )
  returning id into v_appointment_id;

  select full_name into v_patient_name from public.profiles where id = v_patient_id;

  insert into public.notifications (user_id, category, title, body, action_route, metadata)
  values (
    v_slot.doctor_id,
    'appointment',
    'New Appointment Request',
    coalesce(v_patient_name, 'A patient') || ' requested a consultation (' || coalesce(p_accessibility_mode, 'Standard') || ').',
    '/doctor/appointments',
    jsonb_build_object('appointment_id', v_appointment_id, 'slot_id', v_slot.id)
  );

  return v_appointment_id;
end;
$$;

create or replace function public.update_appointment_status(
  p_appointment_id uuid,
  p_new_status text
)
returns void
language plpgsql
security definer
set search_path = public
as $$
declare
  v_uid uuid := auth.uid();
  v_apt public.appointments%rowtype;
begin
  if v_uid is null then
    raise exception 'Authentication required';
  end if;

  select * into v_apt
  from public.appointments
  where id = p_appointment_id
  for update;

  if not found then
    raise exception 'Appointment not found';
  end if;

  if v_uid = v_apt.patient_id then
    if p_new_status <> 'cancelled' then
      raise exception 'Patients may only cancel their own appointments.';
    end if;
  elsif v_uid = v_apt.doctor_id then
    if p_new_status not in ('confirmed', 'declined', 'completed', 'cancelled') then
      raise exception 'Invalid appointment status transition.';
    end if;
  else
    raise exception 'Unauthorized appointment access.';
  end if;

  update public.appointments
  set status = p_new_status
  where id = v_apt.id;

  if p_new_status in ('cancelled', 'declined') and v_apt.slot_id is not null then
    update public.appointment_slots
    set status = 'available'
    where id = v_apt.slot_id and starts_at > now();
  end if;

  if v_uid = v_apt.doctor_id then
    insert into public.notifications (user_id, category, title, body, action_route, metadata)
    values (
      v_apt.patient_id,
      'appointment',
      'Appointment ' || initcap(p_new_status),
      'Your consultation status was updated to ' || p_new_status || '.',
      '/consult?tab=appointments',
      jsonb_build_object('appointment_id', v_apt.id, 'status', p_new_status)
    );
  else
    insert into public.notifications (user_id, category, title, body, action_route, metadata)
    values (
      v_apt.doctor_id,
      'appointment',
      'Appointment Cancelled by Patient',
      'An upcoming appointment slot has been released back to your schedule.',
      '/doctor/appointments',
      jsonb_build_object('appointment_id', v_apt.id, 'status', p_new_status)
    );
  end if;
end;
$$;

-- ============================================================================
-- 5. ENABLE ROW LEVEL SECURITY & IDEMPOTENT POLICIES
-- ============================================================================

alter table public.profiles enable row level security;
alter table public.doctor_profiles enable row level security;
alter table public.patient_profiles enable row level security;
alter table public.doctor_availability enable row level security;
alter table public.appointment_slots enable row level security;
alter table public.appointments enable row level security;
alter table public.call_sessions enable row level security;
alter table public.notifications enable row level security;
alter table public.consultation_transcripts enable row level security;
alter table public.consultation_memos enable row level security;
alter table public.medical_records enable row level security;
alter table public.medical_access_requests enable row level security;
alter table public.family_members enable row level security;
alter table public.family_relationships enable row level security;
alter table public.reminders enable row level security;
alter table public.emergency_contacts enable row level security;
alter table public.pain_logs enable row level security;

-- profiles
drop policy if exists "Users view own profile or care-counterpart basic profile" on public.profiles;
create policy "Users view own profile or care-counterpart basic profile"
  on public.profiles for select
  using (
    auth.uid() = id
    or exists (
      select 1 from public.doctor_profiles dp
      where dp.user_id = profiles.id and dp.verification_status = 'verified'
    )
    or public.has_care_relationship(auth.uid(), id)
  );

drop policy if exists "Users insert own profile" on public.profiles;
create policy "Users insert own profile"
  on public.profiles for insert
  with check (auth.uid() = id);

drop policy if exists "Users update own profile" on public.profiles;
create policy "Users update own profile"
  on public.profiles for update
  using (auth.uid() = id)
  with check (auth.uid() = id);

-- doctor_profiles
drop policy if exists "Doctors view own profile; patients view verified doctors" on public.doctor_profiles;
create policy "Doctors view own profile; patients view verified doctors"
  on public.doctor_profiles for select
  using (
    auth.uid() = user_id
    or verification_status = 'verified'
    or public.is_hackathon_demo_mode()
  );

drop policy if exists "Doctors insert own pending profile" on public.doctor_profiles;
create policy "Doctors insert own pending profile"
  on public.doctor_profiles for insert
  with check (auth.uid() = user_id and verification_status = 'pending');

drop policy if exists "Doctors update own non-verification fields" on public.doctor_profiles;
create policy "Doctors update own non-verification fields"
  on public.doctor_profiles for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- patient_profiles
drop policy if exists "Patients view own profile; authorized doctors view care patients" on public.patient_profiles;
create policy "Patients view own profile; authorized doctors view care patients"
  on public.patient_profiles for select
  using (auth.uid() = user_id or public.has_care_relationship(auth.uid(), user_id));

drop policy if exists "Patients insert own profile" on public.patient_profiles;
create policy "Patients insert own profile"
  on public.patient_profiles for insert
  with check (auth.uid() = user_id);

drop policy if exists "Patients update own profile" on public.patient_profiles;
create policy "Patients update own profile"
  on public.patient_profiles for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- doctor_availability
drop policy if exists "Authenticated users read availability of verified doctors or own" on public.doctor_availability;
create policy "Authenticated users read availability of verified doctors or own"
  on public.doctor_availability for select
  using (
    auth.uid() = doctor_id
    or exists (
      select 1 from public.doctor_profiles dp
      where dp.user_id = doctor_id and dp.verification_status = 'verified'
    )
  );

drop policy if exists "Doctors manage own availability" on public.doctor_availability;
create policy "Doctors manage own availability"
  on public.doctor_availability for all
  using (auth.uid() = doctor_id)
  with check (auth.uid() = doctor_id);

-- appointment_slots
drop policy if exists "Read available slots of verified doctors or own slots" on public.appointment_slots;
create policy "Read available slots of verified doctors or own slots"
  on public.appointment_slots for select
  using (
    auth.uid() = doctor_id
    or (
      status = 'available'
      and exists (
        select 1 from public.doctor_profiles dp
        where dp.user_id = doctor_id
          and (dp.verification_status = 'verified' or public.is_hackathon_demo_mode())
      )
    )
    or exists (
      select 1 from public.appointments a
      where a.slot_id = appointment_slots.id and a.patient_id = auth.uid()
    )
  );

drop policy if exists "Doctors manage own unbooked slots" on public.appointment_slots;
create policy "Doctors manage own unbooked slots"
  on public.appointment_slots for insert
  with check (auth.uid() = doctor_id);

drop policy if exists "Doctors update own unbooked slots" on public.appointment_slots;
create policy "Doctors update own unbooked slots"
  on public.appointment_slots for update
  using (auth.uid() = doctor_id and status <> 'booked')
  with check (auth.uid() = doctor_id);

drop policy if exists "Doctors delete own unbooked slots" on public.appointment_slots;
create policy "Doctors delete own unbooked slots"
  on public.appointment_slots for delete
  using (auth.uid() = doctor_id and status <> 'booked');

-- appointments
drop policy if exists "Participants view own appointments" on public.appointments;
create policy "Participants view own appointments"
  on public.appointments for select
  using (auth.uid() = patient_id or auth.uid() = doctor_id);

-- call_sessions
drop policy if exists "Call participants read own call sessions" on public.call_sessions;
create policy "Call participants read own call sessions"
  on public.call_sessions for select
  using (auth.uid() = doctor_id or auth.uid() = patient_id);

drop policy if exists "Verified doctor or participant creates call session" on public.call_sessions;
create policy "Verified doctor or participant creates call session"
  on public.call_sessions for insert
  with check (
    auth.uid() = initiator_id
    and (auth.uid() = doctor_id or auth.uid() = patient_id)
  );

drop policy if exists "Call participants update active call status" on public.call_sessions;
create policy "Call participants update active call status"
  on public.call_sessions for update
  using (auth.uid() = doctor_id or auth.uid() = patient_id)
  with check (auth.uid() = doctor_id or auth.uid() = patient_id);

-- notifications
drop policy if exists "Users view and update own notifications" on public.notifications;
create policy "Users view and update own notifications"
  on public.notifications for select
  using (auth.uid() = user_id);

drop policy if exists "Users mark own notifications read" on public.notifications;
create policy "Users mark own notifications read"
  on public.notifications for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

drop policy if exists "Authenticated counterpart inserts call/care notifications" on public.notifications;
create policy "Authenticated counterpart inserts call/care notifications"
  on public.notifications for insert
  with check (
    auth.uid() = user_id
    or public.has_care_relationship(auth.uid(), user_id)
    or public.has_care_relationship(user_id, auth.uid())
  );

-- consultation_transcripts
drop policy if exists "Call participants read and write transcripts" on public.consultation_transcripts;
create policy "Call participants read and write transcripts"
  on public.consultation_transcripts for select
  using (
    exists (
      select 1 from public.call_sessions cs
      where cs.id = call_session_id
        and (cs.doctor_id = auth.uid() or cs.patient_id = auth.uid())
    )
  );

drop policy if exists "Call participants insert transcripts" on public.consultation_transcripts;
create policy "Call participants insert transcripts"
  on public.consultation_transcripts for insert
  with check (
    auth.uid() = speaker_id
    and exists (
      select 1 from public.call_sessions cs
      where cs.id = call_session_id
        and (cs.doctor_id = auth.uid() or cs.patient_id = auth.uid())
    )
  );

drop policy if exists "Patient confirms or corrects own transcript lines" on public.consultation_transcripts;
create policy "Patient confirms or corrects own transcript lines"
  on public.consultation_transcripts for update
  using (
    exists (
      select 1 from public.call_sessions cs
      where cs.id = call_session_id and cs.patient_id = auth.uid()
    )
  );

-- consultation_memos
drop policy if exists "Patients and care-team doctors view memos" on public.consultation_memos;
create policy "Patients and care-team doctors view memos"
  on public.consultation_memos for select
  using (
    auth.uid() = patient_id
    or auth.uid() = doctor_id
    or public.has_care_relationship(auth.uid(), patient_id)
  );

drop policy if exists "Patients and care doctors insert memos" on public.consultation_memos;
create policy "Patients and care doctors insert memos"
  on public.consultation_memos for insert
  with check (
    auth.uid() = patient_id
    or (auth.uid() = doctor_id and public.has_care_relationship(auth.uid(), patient_id))
  );

drop policy if exists "Patients and issuing doctor update memos" on public.consultation_memos;
create policy "Patients and issuing doctor update memos"
  on public.consultation_memos for update
  using (auth.uid() = patient_id or auth.uid() = doctor_id);

-- medical_records
drop policy if exists "Patient or consent-approved doctor reads medical records" on public.medical_records;
create policy "Patient or consent-approved doctor reads medical records"
  on public.medical_records for select
  using (
    auth.uid() = patient_id
    or public.has_approved_record_access(auth.uid(), patient_id)
  );

drop policy if exists "Patient uploads own medical records" on public.medical_records;
create policy "Patient uploads own medical records"
  on public.medical_records for insert
  with check (auth.uid() = patient_id and auth.uid() = uploaded_by);

drop policy if exists "Patient deletes own medical records" on public.medical_records;
create policy "Patient deletes own medical records"
  on public.medical_records for delete
  using (auth.uid() = patient_id);

-- medical_access_requests
drop policy if exists "Patient and doctor read own access requests" on public.medical_access_requests;
create policy "Patient and doctor read own access requests"
  on public.medical_access_requests for select
  using (auth.uid() = patient_id or auth.uid() = doctor_id);

drop policy if exists "Care doctor creates medical access request" on public.medical_access_requests;
create policy "Care doctor creates medical access request"
  on public.medical_access_requests for insert
  with check (
    auth.uid() = doctor_id
    and public.has_care_relationship(auth.uid(), patient_id)
  );

drop policy if exists "Patient approves, declines, or revokes access requests" on public.medical_access_requests;
create policy "Patient approves, declines, or revokes access requests"
  on public.medical_access_requests for update
  using (auth.uid() = patient_id)
  with check (auth.uid() = patient_id);

-- family_members & family_relationships
drop policy if exists "Patient manages own family tree; approved doctor views consented members" on public.family_members;
create policy "Patient manages own family tree; approved doctor views consented members"
  on public.family_members for select
  using (
    auth.uid() = owner_patient_id
    or (
      consent_visible = true
      and public.has_approved_record_access(auth.uid(), owner_patient_id)
      and exists (
        select 1 from public.patient_profiles pp
        where pp.user_id = owner_patient_id and pp.consent_family_share = true
      )
    )
  );

drop policy if exists "Patient modifies own family members" on public.family_members;
create policy "Patient modifies own family members"
  on public.family_members for all
  using (auth.uid() = owner_patient_id)
  with check (auth.uid() = owner_patient_id);

drop policy if exists "Patient manages own family relationships" on public.family_relationships;
create policy "Patient manages own family relationships"
  on public.family_relationships for all
  using (auth.uid() = owner_patient_id)
  with check (auth.uid() = owner_patient_id);

-- reminders, emergency_contacts, pain_logs
drop policy if exists "Patient manages own reminders" on public.reminders;
create policy "Patient manages own reminders"
  on public.reminders for all
  using (auth.uid() = patient_id)
  with check (auth.uid() = patient_id);

drop policy if exists "Patient manages own emergency contacts" on public.emergency_contacts;
create policy "Patient manages own emergency contacts"
  on public.emergency_contacts for all
  using (auth.uid() = patient_id)
  with check (auth.uid() = patient_id);

drop policy if exists "Patient or care doctor views pain logs" on public.pain_logs;
create policy "Patient or care doctor views pain logs"
  on public.pain_logs for select
  using (
    auth.uid() = patient_id
    or public.has_care_relationship(auth.uid(), patient_id)
  );

drop policy if exists "Patient inserts own pain logs" on public.pain_logs;
create policy "Patient inserts own pain logs"
  on public.pain_logs for insert
  with check (auth.uid() = patient_id);

-- ============================================================================
-- 6. REALTIME PUBLICATION & PRIVATE CALL CHANNEL AUTHORIZATION
-- ============================================================================

do $$
begin
  alter publication supabase_realtime add table public.appointments;
exception when duplicate_object then null;
end $$;

do $$
begin
  alter publication supabase_realtime add table public.appointment_slots;
exception when duplicate_object then null;
end $$;

do $$
begin
  alter publication supabase_realtime add table public.call_sessions;
exception when duplicate_object then null;
end $$;

do $$
begin
  alter publication supabase_realtime add table public.notifications;
exception when duplicate_object then null;
end $$;

do $$
begin
  alter publication supabase_realtime add table public.medical_access_requests;
exception when duplicate_object then null;
end $$;

do $$
begin
  alter publication supabase_realtime add table public.consultation_memos;
exception when duplicate_object then null;
end $$;

do $$
begin
  alter publication supabase_realtime add table public.consultation_transcripts;
exception when duplicate_object then null;
end $$;

do $$
begin
  if exists (
    select 1 from information_schema.tables
    where table_schema = 'realtime' and table_name = 'messages'
  ) then
    execute 'drop policy if exists "Call participants exchange signaling on own call channel" on realtime.messages';
    execute 'create policy "Call participants exchange signaling on own call channel"
      on realtime.messages for all to authenticated
      using (
        exists (
          select 1 from public.call_sessions cs
          where cs.channel_name = realtime.topic()
            and (cs.doctor_id = auth.uid() or cs.patient_id = auth.uid())
        )
      )
      with check (
        exists (
          select 1 from public.call_sessions cs
          where cs.channel_name = realtime.topic()
            and (cs.doctor_id = auth.uid() or cs.patient_id = auth.uid())
        )
      )';
  end if;
exception when others then
  null;
end $$;

-- ============================================================================
-- 7. PRIVATE STORAGE BUCKETS & POLICIES
-- ============================================================================

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values
  ('profile-pictures', 'profile-pictures', false, 5242880, array['image/jpeg', 'image/png', 'image/webp']),
  ('medical-documents', 'medical-documents', false, 26214400, array['application/pdf', 'image/jpeg', 'image/png', 'image/webp']),
  ('lab-reports', 'lab-reports', false, 26214400, array['application/pdf', 'image/jpeg', 'image/png', 'image/webp']),
  ('prescriptions', 'prescriptions', false, 26214400, array['application/pdf', 'image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do update
set
  public = excluded.public,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "Owner manages own profile picture" on storage.objects;
create policy "Owner manages own profile picture"
  on storage.objects for all
  to authenticated
  using (
    bucket_id = 'profile-pictures'
    and (storage.foldername(name))[1] = auth.uid()::text
  )
  with check (
    bucket_id = 'profile-pictures'
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "Authenticated users read verified doctor or care counterpart photos" on storage.objects;
create policy "Authenticated users read verified doctor or care counterpart photos"
  on storage.objects for select
  to authenticated
  using (
    bucket_id = 'profile-pictures'
    and (
      (storage.foldername(name))[1] = auth.uid()::text
      or exists (
        select 1 from public.doctor_profiles dp
        where dp.user_id::text = (storage.foldername(name))[1]
          and dp.verification_status = 'verified'
      )
      or public.has_care_relationship(auth.uid(), ((storage.foldername(name))[1])::uuid)
      or public.has_care_relationship(((storage.foldername(name))[1])::uuid, auth.uid())
    )
  );

drop policy if exists "Patient manages own clinical documents" on storage.objects;
create policy "Patient manages own clinical documents"
  on storage.objects for all
  to authenticated
  using (
    bucket_id in ('medical-documents', 'lab-reports', 'prescriptions')
    and (storage.foldername(name))[1] = auth.uid()::text
  )
  with check (
    bucket_id in ('medical-documents', 'lab-reports', 'prescriptions')
    and (storage.foldername(name))[1] = auth.uid()::text
  );

drop policy if exists "Consent-approved doctor reads clinical documents" on storage.objects;
create policy "Consent-approved doctor reads clinical documents"
  on storage.objects for select
  to authenticated
  using (
    bucket_id in ('medical-documents', 'lab-reports', 'prescriptions')
    and public.has_approved_record_access(auth.uid(), ((storage.foldername(name))[1])::uuid)
  );

-- ============================================================================
-- 8. SAFE BACKFILL FOR EXISTING auth.users ACCOUNTS
--    - Does NOT delete or alter any auth.users account.
--    - Strictly forces verification_status = 'pending' for any doctor profile.
--    - Never trusts user-editable metadata to grant verified/admin privileges.
-- ============================================================================

do $$
declare
  u record;
  v_role text;
  v_name text;
  v_phone text;
  v_dob date;
  v_exp int;
  v_reg_no text;
begin
  for u in select id, email, raw_user_meta_data from auth.users loop
    -- Only 'patient' or unverified 'doctor' account type; never trust verified/admin flags.
    v_role := case
      when coalesce(u.raw_user_meta_data ->> 'role', '') = 'doctor' then 'doctor'
      else 'patient'
    end;

    v_name := coalesce(
      nullif(trim(u.raw_user_meta_data ->> 'full_name'), ''),
      split_part(coalesce(u.email, 'user'), '@', 1)
    );
    v_phone := nullif(trim(u.raw_user_meta_data ->> 'phone'), '');

    insert into public.profiles (id, role, full_name, email, phone, avatar_path)
    values (
      u.id,
      v_role,
      v_name,
      coalesce(u.email, ''),
      v_phone,
      u.raw_user_meta_data ->> 'avatar_path'
    )
    on conflict (id) do nothing;

    -- Read the authoritative stored role from public.profiles
    select role into v_role from public.profiles where id = u.id;

    if v_role = 'doctor' then
      begin
        v_exp := coalesce(nullif(trim(u.raw_user_meta_data ->> 'experience_years'), '')::int, 0);
      exception when others then
        v_exp := 0;
      end;

      v_reg_no := coalesce(
        nullif(trim(u.raw_user_meta_data ->> 'medical_registration_number'), ''),
        'PENDING-' || left(u.id::text, 8)
      );
      if exists (
        select 1 from public.doctor_profiles
        where medical_registration_number = v_reg_no and user_id <> u.id
      ) then
        v_reg_no := v_reg_no || '-' || left(u.id::text, 6);
      end if;

      insert into public.doctor_profiles (
        user_id,
        full_name,
        specialization,
        qualifications,
        medical_registration_number,
        experience_years,
        consultation_details,
        avatar_path,
        verification_status
      )
      values (
        u.id,
        v_name,
        coalesce(nullif(trim(u.raw_user_meta_data ->> 'specialization'), ''), 'General Physician'),
        coalesce(nullif(trim(u.raw_user_meta_data ->> 'qualifications'), ''), 'MBBS'),
        v_reg_no,
        greatest(0, v_exp),
        coalesce(u.raw_user_meta_data ->> 'consultation_details', ''),
        u.raw_user_meta_data ->> 'avatar_path',
        'pending'
      )
      on conflict (user_id) do nothing;
    else
      begin
        v_dob := nullif(trim(u.raw_user_meta_data ->> 'date_of_birth'), '')::date;
      exception when others then
        v_dob := null;
      end;

      insert into public.patient_profiles (
        user_id,
        date_of_birth,
        accessibility_mode
      )
      values (
        u.id,
        v_dob,
        coalesce(nullif(trim(u.raw_user_meta_data ->> 'accessibility_mode'), ''), 'combined')
      )
      on conflict (user_id) do nothing;

      if not exists (
        select 1 from public.family_members
        where owner_patient_id = u.id and is_self = true
      ) then
        insert into public.family_members (
          owner_patient_id,
          full_name,
          relation,
          generation,
          consent_visible,
          is_self
        )
        values (u.id, v_name, 'You', 2, true, true);
      end if;
    end if;
  end loop;
end $$;
