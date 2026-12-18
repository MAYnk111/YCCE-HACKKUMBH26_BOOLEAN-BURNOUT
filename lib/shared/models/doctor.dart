class Doctor {
  const Doctor({
    required this.id,
    required this.name,
    required this.specialty,
    required this.hospital,
    required this.experienceYears,
    required this.rating,
    required this.languages,
    required this.accessibilitySupport,
    required this.nextSlot,
    required this.availableSlots,
    required this.bio,
    required this.isAvailableNow,
    this.avatarAsset,
    this.initials = 'DR',
    this.isDemoData = true,
  });

  final String id;
  final String name;
  final String specialty;
  final String hospital;
  final int experienceYears;
  final double rating;
  final List<String> languages;
  final List<String> accessibilitySupport;
  final String nextSlot;
  final List<String> availableSlots;
  final String bio;
  final bool isAvailableNow;
  final String? avatarAsset;
  final String initials;
  final bool isDemoData;
}

enum ConsultationStatus {
  upcoming,
  completed,
  cancelled,
}

class ConsultationAppointment {
  const ConsultationAppointment({
    required this.id,
    required this.doctor,
    required this.dateLabel,
    required this.timeLabel,
    required this.status,
    required this.accessibilityModeLabel,
    this.summaryNotes,
    this.isDemoData = true,
  });

  final String id;
  final Doctor doctor;
  final String dateLabel;
  final String timeLabel;
  final ConsultationStatus status;
  final String accessibilityModeLabel;
  final String? summaryNotes;
  final bool isDemoData;

  ConsultationAppointment copyWith({
    ConsultationStatus? status,
    String? dateLabel,
    String? timeLabel,
    String? summaryNotes,
  }) {
    return ConsultationAppointment(
      id: id,
      doctor: doctor,
      dateLabel: dateLabel ?? this.dateLabel,
      timeLabel: timeLabel ?? this.timeLabel,
      status: status ?? this.status,
      accessibilityModeLabel: accessibilityModeLabel,
      summaryNotes: summaryNotes ?? this.summaryNotes,
      isDemoData: isDemoData,
    );
  }
}

class TranscriptEntry {
  const TranscriptEntry({
    required this.id,
    required this.isDoctor,
    required this.speakerLabel,
    required this.timestampLabel,
    required this.text,
    this.translationLabel,
    this.confidence = 0.96,
    this.isConfirmedByPatient = true,
  });

  final String id;
  final bool isDoctor;
  final String speakerLabel;
  final String timestampLabel;
  final String text;
  final String? translationLabel;
  final double confidence;
  final bool isConfirmedByPatient;

  TranscriptEntry copyWith({
    String? text,
    bool? isConfirmedByPatient,
    double? confidence,
  }) {
    return TranscriptEntry(
      id: id,
      isDoctor: isDoctor,
      speakerLabel: speakerLabel,
      timestampLabel: timestampLabel,
      text: text ?? this.text,
      translationLabel: translationLabel,
      confidence: confidence ?? this.confidence,
      isConfirmedByPatient: isConfirmedByPatient ?? this.isConfirmedByPatient,
    );
  }
}
