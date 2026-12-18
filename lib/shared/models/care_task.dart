enum CareColumn {
  toDo('To Do'),
  scheduled('Scheduled'),
  completed('Completed');

  const CareColumn(this.label);
  final String label;
}

enum CareTaskType {
  medication('Medication'),
  followUp('Follow-up Consultation'),
  labTest('Lab Test'),
  symptomMonitoring('Symptom Monitoring'),
  uploadReport('Upload Report'),
  doctorInstruction('Doctor Instruction');

  const CareTaskType(this.label);
  final String label;
}

enum CareTaskSource {
  doctorApproved('Doctor Approved'),
  aiExtracted('AI-Extracted Suggestion');

  const CareTaskSource(this.label);
  final String label;
}

class CareTask {
  const CareTask({
    required this.id,
    required this.title,
    required this.description,
    required this.type,
    required this.column,
    required this.source,
    this.scheduledTimeLabel,
    this.scheduledSlotLabel,
    this.dueDateLabel,
    this.isConfirmed = false,
    this.completedAtLabel,
    this.clinicalNotes,
    this.isDemoData = true,
  });

  final String id;
  final String title;
  final String description;
  final CareTaskType type;
  final CareColumn column;
  final CareTaskSource source;
  final String? scheduledTimeLabel;
  final String? scheduledSlotLabel;
  final String? dueDateLabel;
  final bool isConfirmed;
  final String? completedAtLabel;
  final String? clinicalNotes;
  final bool isDemoData;

  CareTask copyWith({
    String? title,
    String? description,
    CareTaskType? type,
    CareColumn? column,
    CareTaskSource? source,
    String? scheduledTimeLabel,
    String? scheduledSlotLabel,
    String? dueDateLabel,
    bool? isConfirmed,
    String? completedAtLabel,
    String? clinicalNotes,
  }) {
    return CareTask(
      id: id,
      title: title ?? this.title,
      description: description ?? this.description,
      type: type ?? this.type,
      column: column ?? this.column,
      source: source ?? this.source,
      scheduledTimeLabel: scheduledTimeLabel ?? this.scheduledTimeLabel,
      scheduledSlotLabel: scheduledSlotLabel ?? this.scheduledSlotLabel,
      dueDateLabel: dueDateLabel ?? this.dueDateLabel,
      isConfirmed: isConfirmed ?? this.isConfirmed,
      completedAtLabel: completedAtLabel ?? this.completedAtLabel,
      clinicalNotes: clinicalNotes ?? this.clinicalNotes,
      isDemoData: isDemoData,
    );
  }
}
