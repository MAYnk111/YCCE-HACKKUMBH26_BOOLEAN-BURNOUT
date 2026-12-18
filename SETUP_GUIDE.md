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

## 2. Apply Supabase SQL Migrations
Run the three migration files in order inside **Supabase Dashboard -> SQL Editor** (or via `supabase db push` if linked with Supabase CLI):

1. `supabase/migrations/0001_initial_schema.sql` — Creates all 17 core tables (`profiles`, `doctor_profiles`, `patient_profiles`, `doctor_availability`, `appointment_slots`, `appointments`, `call_sessions`, `notifications`, `consultation_transcripts`, `consultation_memos`, `medical_records`, `medical_access_requests`, `family_members`, `family_relationships`, `reminders`, `emergency_contacts`, `pain_logs`), constraints, indexes, and `updated_at` triggers.
2. `supabase/migrations/0002_rls_and_functions.sql` — Enables Row Level Security on every table, adds role/verification anti-escalation triggers, creates `public_verified_doctors` view, atomic `book_appointment_slot` and `update_appointment_status` RPCs, and enables `supabase_realtime` publication.
3. `supabase/migrations/0003_storage_buckets.sql` — Creates the four private storage buckets (`profile-pictures`, `medical-documents`, `lab-reports`, `prescriptions`) and RLS policies for owner & consent-approved doctor access.

## 3. Verifying a Doctor Account (Admin Only)
Doctor accounts always register with `verification_status = 'pending'`. Users cannot self-verify. To approve a doctor in Supabase SQL Editor:

```sql
update public.doctor_profiles
set verification_status = 'verified'
where medical_registration_number = '<REG_NUMBER>';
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
