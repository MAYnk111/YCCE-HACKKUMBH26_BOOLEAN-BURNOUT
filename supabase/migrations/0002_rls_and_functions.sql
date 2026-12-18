-- ============================================================================
-- Cedalion Healthcare Platform - Auth Triggers, Atomic RPCs, RLS & Realtime
-- ============================================================================

-- 1. Guard: Prevent users from mutating their role or self-verifying as doctor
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

-- 2. Auth Signup Trigger: auto-provision profile + role sub-profile on signup
--    Strictly forces doctor verification_status = 'pending' and avoids signup abort.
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

-- 3. Public Verified Doctor Discovery View (only approved professional fields)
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
where dp.verification_status = 'verified';

grant select on public.public_verified_doctors to authenticated;

-- 4. Helper Predicates for RLS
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

-- 5. Atomic Booking RPC (prevents double-booking via row lock)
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

  select (verification_status = 'verified' and is_accepting_consultations)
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

-- 6. Atomic Appointment Status Transition RPC (frees slot on cancel/decline)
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

-- 7. Enable Row Level Security on ALL sensitive tables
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

-- Profiles policies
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

create policy "Users insert own profile"
  on public.profiles for insert
  with check (auth.uid() = id);

create policy "Users update own profile"
  on public.profiles for update
  using (auth.uid() = id)
  with check (auth.uid() = id);

-- Doctor profiles policies
create policy "Doctors view own profile; patients view verified doctors"
  on public.doctor_profiles for select
  using (
    auth.uid() = user_id
    or verification_status = 'verified'
  );

create policy "Doctors insert own pending profile"
  on public.doctor_profiles for insert
  with check (auth.uid() = user_id and verification_status = 'pending');

create policy "Doctors update own non-verification fields"
  on public.doctor_profiles for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- Patient profiles policies
create policy "Patients view own profile; authorized doctors view care patients"
  on public.patient_profiles for select
  using (
    auth.uid() = user_id
    or public.has_care_relationship(auth.uid(), user_id)
  );

create policy "Patients insert own profile"
  on public.patient_profiles for insert
  with check (auth.uid() = user_id);

create policy "Patients update own profile"
  on public.patient_profiles for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- Doctor availability policies
create policy "Authenticated users read availability of verified doctors or own"
  on public.doctor_availability for select
  using (
    auth.uid() = doctor_id
    or exists (
      select 1 from public.doctor_profiles dp
      where dp.user_id = doctor_id and dp.verification_status = 'verified'
    )
  );

create policy "Doctors manage own availability"
  on public.doctor_availability for all
  using (auth.uid() = doctor_id)
  with check (auth.uid() = doctor_id);

-- Appointment slots policies
create policy "Read available slots of verified doctors or own slots"
  on public.appointment_slots for select
  using (
    auth.uid() = doctor_id
    or (
      status = 'available'
      and exists (
        select 1 from public.doctor_profiles dp
        where dp.user_id = doctor_id and dp.verification_status = 'verified'
      )
    )
    or exists (
      select 1 from public.appointments a
      where a.slot_id = appointment_slots.id and a.patient_id = auth.uid()
    )
  );

create policy "Doctors manage own unbooked slots"
  on public.appointment_slots for insert
  with check (auth.uid() = doctor_id);

create policy "Doctors update own unbooked slots"
  on public.appointment_slots for update
  using (auth.uid() = doctor_id and status <> 'booked')
  with check (auth.uid() = doctor_id);

create policy "Doctors delete own unbooked slots"
  on public.appointment_slots for delete
  using (auth.uid() = doctor_id and status <> 'booked');

-- Appointments policies
create policy "Participants view own appointments"
  on public.appointments for select
  using (auth.uid() = patient_id or auth.uid() = doctor_id);

-- Call sessions policies
create policy "Call participants read own call sessions"
  on public.call_sessions for select
  using (auth.uid() = doctor_id or auth.uid() = patient_id);

create policy "Verified doctor or participant creates call session"
  on public.call_sessions for insert
  with check (
    auth.uid() = initiator_id
    and (auth.uid() = doctor_id or auth.uid() = patient_id)
  );

create policy "Call participants update active call status"
  on public.call_sessions for update
  using (auth.uid() = doctor_id or auth.uid() = patient_id)
  with check (auth.uid() = doctor_id or auth.uid() = patient_id);

-- Notifications policies
create policy "Users view and update own notifications"
  on public.notifications for select
  using (auth.uid() = user_id);

create policy "Users mark own notifications read"
  on public.notifications for update
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

create policy "Authenticated counterpart inserts call/care notifications"
  on public.notifications for insert
  with check (
    auth.uid() = user_id
    or public.has_care_relationship(auth.uid(), user_id)
    or public.has_care_relationship(user_id, auth.uid())
  );

-- Consultation transcripts policies
create policy "Call participants read and write transcripts"
  on public.consultation_transcripts for select
  using (
    exists (
      select 1 from public.call_sessions cs
      where cs.id = call_session_id
        and (cs.doctor_id = auth.uid() or cs.patient_id = auth.uid())
    )
  );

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

create policy "Patient confirms or corrects own transcript lines"
  on public.consultation_transcripts for update
  using (
    exists (
      select 1 from public.call_sessions cs
      where cs.id = call_session_id and cs.patient_id = auth.uid()
    )
  );

-- Consultation memos (Care Board) policies
create policy "Patients and care-team doctors view memos"
  on public.consultation_memos for select
  using (
    auth.uid() = patient_id
    or auth.uid() = doctor_id
    or public.has_care_relationship(auth.uid(), patient_id)
  );

create policy "Patients and care doctors insert memos"
  on public.consultation_memos for insert
  with check (
    auth.uid() = patient_id
    or (auth.uid() = doctor_id and public.has_care_relationship(auth.uid(), patient_id))
  );

create policy "Patients and issuing doctor update memos"
  on public.consultation_memos for update
  using (auth.uid() = patient_id or auth.uid() = doctor_id);

-- Medical records policies (strict consent-based access)
create policy "Patient or consent-approved doctor reads medical records"
  on public.medical_records for select
  using (
    auth.uid() = patient_id
    or public.has_approved_record_access(auth.uid(), patient_id)
  );

create policy "Patient uploads own medical records"
  on public.medical_records for insert
  with check (auth.uid() = patient_id and auth.uid() = uploaded_by);

create policy "Patient deletes own medical records"
  on public.medical_records for delete
  using (auth.uid() = patient_id);

-- Medical access requests policies
create policy "Patient and doctor read own access requests"
  on public.medical_access_requests for select
  using (auth.uid() = patient_id or auth.uid() = doctor_id);

create policy "Care doctor creates medical access request"
  on public.medical_access_requests for insert
  with check (
    auth.uid() = doctor_id
    and public.has_care_relationship(auth.uid(), patient_id)
  );

create policy "Patient approves, declines, or revokes access requests"
  on public.medical_access_requests for update
  using (auth.uid() = patient_id)
  with check (auth.uid() = patient_id);

-- Family members & relationships policies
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

create policy "Patient modifies own family members"
  on public.family_members for all
  using (auth.uid() = owner_patient_id)
  with check (auth.uid() = owner_patient_id);

create policy "Patient manages own family relationships"
  on public.family_relationships for all
  using (auth.uid() = owner_patient_id)
  with check (auth.uid() = owner_patient_id);

-- Reminders & emergency contacts
create policy "Patient manages own reminders"
  on public.reminders for all
  using (auth.uid() = patient_id)
  with check (auth.uid() = patient_id);

create policy "Patient manages own emergency contacts"
  on public.emergency_contacts for all
  using (auth.uid() = patient_id)
  with check (auth.uid() = patient_id);

-- Pain logs policies
create policy "Patient or care doctor views pain logs"
  on public.pain_logs for select
  using (
    auth.uid() = patient_id
    or public.has_care_relationship(auth.uid(), patient_id)
  );

create policy "Patient inserts own pain logs"
  on public.pain_logs for insert
  with check (auth.uid() = patient_id);

-- 8. Realtime Publication
do $$
begin
  alter publication supabase_realtime add table public.appointments;
  alter publication supabase_realtime add table public.appointment_slots;
  alter publication supabase_realtime add table public.call_sessions;
  alter publication supabase_realtime add table public.notifications;
  alter publication supabase_realtime add table public.medical_access_requests;
  alter publication supabase_realtime add table public.consultation_memos;
  alter publication supabase_realtime add table public.consultation_transcripts;
exception when duplicate_object then
  null;
end $$;

-- 9. Optional Realtime Broadcast Authorization on private call channels
do $$
begin
  if exists (
    select 1 from information_schema.tables
    where table_schema = 'realtime' and table_name = 'messages'
  ) then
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
