-- ============================================================================
-- Cedalion Healthcare Platform - Private Storage Buckets & RLS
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

-- Profile Pictures: owner uploads/updates in folder <auth.uid()>/...;
-- authenticated users can sign/read profile photos of verified doctors or care counterparts.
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

-- Private Clinical Buckets: path convention <patient_uid>/<filename>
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

create policy "Consent-approved doctor reads clinical documents"
  on storage.objects for select
  to authenticated
  using (
    bucket_id in ('medical-documents', 'lab-reports', 'prescriptions')
    and public.has_approved_record_access(auth.uid(), ((storage.foldername(name))[1])::uuid)
  );
