import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../../core/animations/cedalion_animations.dart';
import '../../core/theme/cedalion_colors.dart';
import '../../core/theme/cedalion_typography.dart';
import '../../core/widgets/cedalion_logo.dart';
import '../../shared/models/backend_models.dart';
import '../../shared/models/care_task.dart';
import '../../shared/models/family_member.dart';
import '../../shared/models/medical_record.dart';
import '../../shared/providers/app_providers.dart';
import '../authentication/auth_provider.dart';

class DoctorPatientsScreen extends ConsumerWidget {
  const DoctorPatientsScreen({super.key});

  void _openPatientClinicalSheet(
    BuildContext context,
    WidgetRef ref,
    CareRelationshipPatient patient,
  ) {
    final repo = ref.read(clinicalRepoProvider);
    final auth = ref.read(authControllerProvider);

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => FutureBuilder(
        future: Future.wait([
          repo.fetchPainLogs(patient.patientId),
          if (patient.accessStatus == 'approved')
            repo.fetchMedicalRecords(patient.patientId)
          else
            Future.value(const <MedicalRecordItem>[]),
          if (patient.accessStatus == 'approved' && patient.consentFamilyShare)
            repo.fetchFamilyMembers(patient.patientId)
          else
            Future.value(const <FamilyMember>[]),
        ]),
        builder: (ctx, snapshot) {
          final painLogs =
              snapshot.hasData ? snapshot.data![0] as List : const [];
          final records = snapshot.hasData
              ? snapshot.data![1] as List<MedicalRecordItem>
              : const <MedicalRecordItem>[];
          final family = snapshot.hasData
              ? snapshot.data![2] as List<FamilyMember>
              : const <FamilyMember>[];

          return SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(20, 14, 20, 28),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  patient.fullName,
                  style: CedalionTypography.serifTitle(
                    fontSize: 22,
                    color: CedalionColors.cream,
                  ),
                ),
                Text(
                  'Accessibility: ${patient.accessibilityMode} • Blood: ${patient.bloodGroup}',
                  style: const TextStyle(
                    color: CedalionColors.goldAccent,
                    fontSize: 13,
                  ),
                ),
                const SizedBox(height: 12),
                if (patient.allergies.isNotEmpty)
                  Text(
                    'Allergies: ${patient.allergies.join(', ')}',
                    style: const TextStyle(color: CedalionColors.cream),
                  ),
                const SizedBox(height: 12),
                if (patient.accessStatus != 'approved')
                  CedalionCreamCard(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Medical Records & Family History Locked',
                          style: CedalionTypography.bodySans(
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'Current status: ${patient.accessStatus}. Patient consent is required to view uploaded documents.',
                          style: CedalionTypography.bodySans(
                            fontSize: 12.5,
                            color: CedalionColors.textOnLightMuted,
                          ),
                        ),
                        const SizedBox(height: 10),
                        ElevatedButton.icon(
                          onPressed: patient.accessStatus == 'pending'
                              ? null
                              : () async {
                                  await repo.requestPatientRecordAccess(
                                    doctorId: auth.user!.id,
                                    patientId: patient.patientId,
                                    doctorName: auth.fullName,
                                  );
                                  ref.invalidate(doctorCarePatientsProvider);
                                  if (ctx.mounted) Navigator.pop(ctx);
                                },
                          icon: const Icon(Icons.verified_user_outlined),
                          label: Text(
                            patient.accessStatus == 'pending'
                                ? 'Access Request Pending'
                                : 'Request Record Access',
                          ),
                        ),
                      ],
                    ),
                  )
                else ...[
                  Text(
                    'Consented Medical Records (${records.length})',
                    style: CedalionTypography.serifTitle(
                      fontSize: 17,
                      color: CedalionColors.cream,
                    ),
                  ),
                  const SizedBox(height: 8),
                  for (final r in records)
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(
                        Icons.description_outlined,
                        color: CedalionColors.goldAccent,
                      ),
                      title: Text(r.fileName),
                      subtitle: Text('${r.category.label} • ${r.formattedSize}'),
                    ),
                  const SizedBox(height: 10),
                  Text(
                    'Shared Family Medical History (${family.length})',
                    style: CedalionTypography.serifTitle(
                      fontSize: 17,
                      color: CedalionColors.cream,
                    ),
                  ),
                  const SizedBox(height: 6),
                  for (final f in family)
                    Text(
                      '• ${f.relation}: ${f.reportedConditions.isEmpty ? "None reported" : f.reportedConditions.join(", ")}',
                      style: const TextStyle(
                        color: CedalionColors.textOnDarkMuted,
                        fontSize: 13,
                      ),
                    ),
                ],
                const SizedBox(height: 14),
                Text(
                  'Reported Pain Logs (${painLogs.length})',
                  style: CedalionTypography.serifTitle(
                    fontSize: 17,
                    color: CedalionColors.cream,
                  ),
                ),
                const SizedBox(height: 14),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton.icon(
                    onPressed: () {
                      Navigator.pop(ctx);
                      _openSendCareMemoSheet(context, ref, patient);
                    },
                    icon: const Icon(Icons.note_add_outlined),
                    label: const Text('Send Doctor-Approved Care Memo'),
                  ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }

  void _openSendCareMemoSheet(
    BuildContext context,
    WidgetRef ref,
    CareRelationshipPatient patient,
  ) {
    final titleCtrl = TextEditingController();
    final descCtrl = TextEditingController();
    CareTaskType type = CareTaskType.medication;

    showCedalionBottomSheet(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => Padding(
          padding: EdgeInsets.fromLTRB(
            20,
            14,
            20,
            MediaQuery.of(ctx).viewInsets.bottom + 24,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Send Care Memo to ${patient.fullName}',
                style: CedalionTypography.serifTitle(
                  fontSize: 20,
                  color: CedalionColors.cream,
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: titleCtrl,
                decoration: const InputDecoration(labelText: 'Care Instruction Title'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: descCtrl,
                maxLines: 3,
                decoration: const InputDecoration(labelText: 'Clinical Details'),
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 8,
                runSpacing: 6,
                children: [
                  for (final t in CareTaskType.values)
                    ChoiceChip(
                      label: Text(t.label),
                      selected: type == t,
                      onSelected: (_) => setSheetState(() => type = t),
                    ),
                ],
              ),
              const SizedBox(height: 14),
              SizedBox(
                width: double.infinity,
                child: ElevatedButton(
                  onPressed: () async {
                    if (titleCtrl.text.trim().isEmpty) return;
                    final docId = ref.read(authControllerProvider).user?.id;
                    await ref.read(clinicalRepoProvider).insertCareMemo(
                          patientId: patient.patientId,
                          doctorId: docId,
                          title: titleCtrl.text.trim(),
                          description: descCtrl.text.trim(),
                          type: type,
                          source: CareTaskSource.doctorApproved,
                        );
                    if (ctx.mounted) Navigator.pop(ctx);
                  },
                  child: const Text('Publish to Patient Care Board'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final patientsAsync = ref.watch(doctorCarePatientsProvider);

    return Scaffold(
      backgroundColor: CedalionColors.darkBackground,
      body: SafeArea(
        bottom: false,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(18, 14, 18, 10),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Patients',
                    style: CedalionTypography.serifTitle(
                      fontSize: 30,
                      color: CedalionColors.cream,
                    ),
                  ),
                  const Text(
                    'Authorized care relationships & consent-based records',
                    style: TextStyle(
                      color: CedalionColors.textOnDarkMuted,
                      fontSize: 13,
                    ),
                  ),
                ],
              ),
            ),
            Expanded(
              child: patientsAsync.when(
                loading: () => const Center(child: CircularProgressIndicator()),
                error: (e, _) => Center(
                  child: Text(
                    'Unable to load patients: $e',
                    style: const TextStyle(color: CedalionColors.textOnDarkMuted),
                  ),
                ),
                data: (patients) {
                  if (patients.isEmpty) {
                    return const Center(
                      child: Padding(
                        padding: EdgeInsets.all(24),
                        child: Text(
                          'Patients appear here once they book an appointment with you.',
                          textAlign: TextAlign.center,
                          style: TextStyle(color: CedalionColors.textOnDarkMuted),
                        ),
                      ),
                    );
                  }
                  return ListView.separated(
                    padding: const EdgeInsets.fromLTRB(18, 4, 18, 28),
                    itemCount: patients.length,
                    separatorBuilder: (_, _) => const SizedBox(height: 12),
                    itemBuilder: (_, idx) {
                      final p = patients[idx];
                      return InkWell(
                        borderRadius: BorderRadius.circular(20),
                        onTap: () =>
                            _openPatientClinicalSheet(context, ref, p),
                        child: CedalionCreamCard(
                          padding: const EdgeInsets.all(14),
                          child: Row(
                            children: [
                              CircleAvatar(
                                backgroundColor: CedalionColors.primary,
                                child: Text(
                                  p.fullName.isNotEmpty
                                      ? p.fullName[0].toUpperCase()
                                      : 'P',
                                  style: const TextStyle(
                                    color: CedalionColors.cream,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      p.fullName,
                                      style: CedalionTypography.bodySans(
                                        fontSize: 15.5,
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                    Text(
                                      'Mode: ${p.accessibilityMode} • Records: ${p.accessStatus}',
                                      style: CedalionTypography.bodySans(
                                        fontSize: 12,
                                        color: CedalionColors.textOnLightMuted,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                              const Icon(
                                Icons.chevron_right_rounded,
                                color: CedalionColors.primary,
                              ),
                            ],
                          ),
                        ),
                      );
                    },
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}
