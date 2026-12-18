# Cedalion — Supabase, WebRTC & Deployment Setup Guide

## 1. Environment Configuration
Copy `.env.example` to `.env` (already gitignored) and configure:

```env
SUPABASE_URL=https://hhgdhegrmmxikgymcoll.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_YrXbi1IaTlO-moStM93vOg_pB4s-b6C
TURN_SERVER_URL=
TURN_USERNAME=
TURN_CREDENTIAL=
FASTAPI_BASE_URL=http://localhost:8000
FASTAPI_WS_URL=ws://localhost:8000/ws
```

> Never commit `.env`, service role keys, database passwords, or TURN credentials.

## 2. Apply Supabase SQL Setup
Open **Supabase Dashboard -> SQL Editor -> New Query** and run the single-file idempotent script:

- `supabase/cedalion_complete_setup.sql` — Creates all 17 tables (`profiles`, `doctor_profiles`, `patient_profiles`, `doctor_availability`, `appointment_slots`, `appointments`, `call_sessions`, `notifications`, `consultation_transcripts`, `consultation_memos`, `medical_records`, `medical_access_requests`, `family_members`, `family_relationships`, `reminders`, `emergency_contacts`, `pain_logs`), `public_verified_doctors` view, atomic booking RPCs (`book_appointment_slot`, `update_appointment_status`), RLS policies, `realtime.messages` private call channel policy, `supabase_realtime` publication, all 4 private storage buckets, and safely backfills profiles for existing `auth.users` accounts.

*(The equivalent modular migration files remain in `supabase/migrations/0001_initial_schema.sql`, `0002_rls_and_functions.sql`, and `0003_storage_buckets.sql`.)*

## 3. Hackathon Demo Mode vs Production Doctor Verification
- **Hackathon Demo Mode (Default for demo builds)**: Set `HACKATHON_DEMO_MODE=true` in `.env` and run `supabase/hackathon_demo_mode.sql` in **Supabase SQL Editor**. Test doctors access the Doctor Dashboard immediately upon signup/login without manual admin approval, and patients can discover and book their slots in real time.
- **Production Mode**: Set `HACKATHON_DEMO_MODE=false` (and keep `demo_doctor_discovery = false` in `app_runtime_flags`). Doctor accounts remain gated by `DoctorVerificationScreen` until verified by an administrator via `supabase/approve_doctor.sql`:

```sql
update public.doctor_profiles dp
set verification_status = 'verified'
from public.profiles p
where dp.user_id = p.id
  and lower(p.email) = lower('doctor@example.com');
```

## 4. Running the Flutter App
```bash
flutter pub get
flutter analyze
flutter run --dart-define-from-file=.env
```

For Android release/debug APK builds:
```bash
flutter build apk --debug --dart-define-from-file=.env
```

## 5. Two-Device WebRTC Video Call Verification Checklist
1. Apply the 3 SQL migrations in Supabase SQL Editor.
2. Register Device A as **Doctor** -> verify via SQL (`verification_status = 'verified'`).
3. Refresh status on Device A -> Doctor Portal opens -> go to **Schedule** -> publish slots.
4. Register Device B as **Patient** -> go to **Consult** -> select the verified doctor -> book a slot atomically.
5. On Device B, tap **Join Room** (Patient Waiting Room) or stay logged in for the in-app **Incoming Video Consultation** banner.
6. On Device A (**Dashboard** or **Appointments**), tap **Start Live Consultation** / **Start Call**.
7. On Device B, tap **Accept** -> verify bidirectional audio/video, mic mute, camera toggle, camera switch, live transcript sync, and synchronized End Call.
8. For cross-network (4G/5G to Wi-Fi) calls behind symmetric NATs, configure `TURN_SERVER_URL`, `TURN_USERNAME`, and `TURN_CREDENTIAL` in `.env`.
