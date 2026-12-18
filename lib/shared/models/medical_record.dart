import '../../core/services/interfaces.dart';

enum DocumentCategory {
  prescription('Prescription'),
  labReport('Lab Report'),
  imaging('Imaging / Scan'),
  consultationMemo('Smart Care Memo'),
  dischargeSummary('Discharge Summary'),
  other('Other Record');

  const DocumentCategory(this.label);
  final String label;
}

class MedicalRecordItem {
  const MedicalRecordItem({
    required this.id,
    required this.fileName,
    required this.fileSizeBytes,
    required this.category,
    required this.dateLabel,
    required this.doctorName,
    this.localPath,
    this.isImage = false,
    this.isPdf = false,
    this.isLocalDemoFile = true,
    this.uploadStage = UploadStage.readyLocalDemo,
    this.uploadProgress = 1.0,
    this.errorMessage,
    this.summary,
  });

  final String id;
  final String fileName;
  final int fileSizeBytes;
  final DocumentCategory category;
  final String dateLabel;
  final String doctorName;
  final String? localPath;
  final bool isImage;
  final bool isPdf;
  final bool isLocalDemoFile;
  final UploadStage uploadStage;
  final double uploadProgress;
  final String? errorMessage;
  final String? summary;

  String get formattedSize {
    if (fileSizeBytes < 1024) return '$fileSizeBytes B';
    if (fileSizeBytes < 1024 * 1024) {
      return '${(fileSizeBytes / 1024).toStringAsFixed(1)} KB';
    }
    return '${(fileSizeBytes / (1024 * 1024)).toStringAsFixed(2)} MB';
  }

  MedicalRecordItem copyWith({
    DocumentCategory? category,
    UploadStage? uploadStage,
    double? uploadProgress,
    String? errorMessage,
    bool clearError = false,
    String? summary,
  }) {
    return MedicalRecordItem(
      id: id,
      fileName: fileName,
      fileSizeBytes: fileSizeBytes,
      category: category ?? this.category,
      dateLabel: dateLabel,
      doctorName: doctorName,
      localPath: localPath,
      isImage: isImage,
      isPdf: isPdf,
      isLocalDemoFile: isLocalDemoFile,
      uploadStage: uploadStage ?? this.uploadStage,
      uploadProgress: uploadProgress ?? this.uploadProgress,
      errorMessage: clearError ? null : (errorMessage ?? this.errorMessage),
      summary: summary ?? this.summary,
    );
  }
}

class DoctorAccessPermission {
  const DoctorAccessPermission({
    required this.id,
    required this.doctorName,
    required this.specialty,
    required this.hasAccess,
    required this.expiresLabel,
    required this.scopeSummary,
  });

  final String id;
  final String doctorName;
  final String specialty;
  final bool hasAccess;
  final String expiresLabel;
  final String scopeSummary;

  DoctorAccessPermission copyWith({
    bool? hasAccess,
    String? expiresLabel,
  }) {
    return DoctorAccessPermission(
      id: id,
      doctorName: doctorName,
      specialty: specialty,
      hasAccess: hasAccess ?? this.hasAccess,
      expiresLabel: expiresLabel ?? this.expiresLabel,
      scopeSummary: scopeSummary,
    );
  }
}
