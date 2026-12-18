import 'dart:typed_data';
import 'package:supabase_flutter/supabase_flutter.dart';
import '../../shared/models/medical_record.dart';
import 'interfaces.dart';

/// Private Supabase Storage service handling validated authenticated uploads,
/// Postgres metadata persistence, and short-lived signed download URLs.
class SupabaseMedicalStorageService {
  SupabaseMedicalStorageService(this._client);

  final SupabaseClient _client;

  static const int maxProfilePhotoBytes = 5 * 1024 * 1024; // 5 MB
  static const int maxClinicalDocBytes = 25 * 1024 * 1024; // 25 MB
  static const Set<String> allowedClinicalExtensions = {
    'pdf',
    'jpg',
    'jpeg',
    'png',
    'webp',
  };
  static const Set<String> allowedImageExtensions = {
    'jpg',
    'jpeg',
    'png',
    'webp',
  };

  static String bucketForCategory(DocumentCategory category) {
    return switch (category) {
      DocumentCategory.prescription => 'prescriptions',
      DocumentCategory.labReport => 'lab-reports',
      _ => 'medical-documents',
    };
  }

  static String mimeForExtension(String ext) {
    return switch (ext.toLowerCase()) {
      'pdf' => 'application/pdf',
      'png' => 'image/png',
      'webp' => 'image/webp',
      _ => 'image/jpeg',
    };
  }

  Future<String> uploadProfilePicture({
    required String userId,
    required String fileName,
    required Uint8List bytes,
  }) async {
    final ext = fileName.split('.').last.toLowerCase();
    if (!allowedImageExtensions.contains(ext)) {
      throw ArgumentError('Unsupported profile image format (.$ext). Use JPG, PNG or WEBP.');
    }
    if (bytes.isEmpty || bytes.length > maxProfilePhotoBytes) {
      throw ArgumentError('Profile image must be between 1 B and 5 MB.');
    }

    final storagePath =
        '$userId/avatar_${DateTime.now().millisecondsSinceEpoch}.$ext';
    await _client.storage.from('profile-pictures').uploadBinary(
          storagePath,
          bytes,
          fileOptions: FileOptions(
            upsert: true,
            contentType: mimeForExtension(ext),
          ),
        );

    await _client.from('profiles').update({'avatar_path': storagePath}).eq('id', userId);
    return storagePath;
  }

  Stream<DocumentUploadProgress> uploadMedicalDocument({
    required String patientId,
    required String fileName,
    required Uint8List bytes,
    required DocumentCategory category,
    String? summary,
  }) async* {
    final ext = fileName.split('.').last.toLowerCase();
    yield const DocumentUploadProgress(
      stage: UploadStage.validating,
      progress: 0.2,
      message: 'Validating file type & size...',
    );

    if (!allowedClinicalExtensions.contains(ext)) {
      yield DocumentUploadProgress(
        stage: UploadStage.error,
        progress: 0.2,
        error: 'Unsupported file type .$ext. Allowed: PDF, JPG, PNG, WEBP.',
      );
      return;
    }

    if (bytes.isEmpty || bytes.length > maxClinicalDocBytes) {
      yield const DocumentUploadProgress(
        stage: UploadStage.error,
        progress: 0.2,
        error: 'Document must be smaller than 25 MB.',
      );
      return;
    }

    final bucket = bucketForCategory(category);
    final sanitized = fileName.replaceAll(RegExp(r'[^a-zA-Z0-9._-]'), '_');
    final storagePath =
        '$patientId/${DateTime.now().millisecondsSinceEpoch}_$sanitized';
    final mime = mimeForExtension(ext);

    try {
      yield DocumentUploadProgress(
        stage: UploadStage.stagingLocally,
        progress: 0.55,
        message: 'Uploading encrypted file to private bucket $bucket...',
      );

      await _client.storage.from(bucket).uploadBinary(
            storagePath,
            bytes,
            fileOptions: FileOptions(upsert: false, contentType: mime),
          );

      yield const DocumentUploadProgress(
        stage: UploadStage.stagingLocally,
        progress: 0.85,
        message: 'Saving metadata record...',
      );

      await _client.from('medical_records').insert({
        'patient_id': patientId,
        'uploaded_by': _client.auth.currentUser!.id,
        'bucket_id': bucket,
        'storage_path': storagePath,
        'file_name': fileName,
        'mime_type': mime,
        'file_size_bytes': bytes.length,
        'category': category.label,
        'summary': summary ?? 'Uploaded privately to Supabase Storage ($bucket)',
      });

      yield DocumentUploadProgress(
        stage: UploadStage.readyLocalDemo,
        progress: 1.0,
        message: 'Stored privately in $bucket',
      );
    } catch (e) {
      yield DocumentUploadProgress(
        stage: UploadStage.error,
        progress: 0.5,
        error: 'Upload failed: $e',
      );
    }
  }

  Future<String> createShortLivedSignedUrl({
    required String bucketId,
    required String storagePath,
    int expiresInSeconds = 120,
  }) async {
    return _client.storage
        .from(bucketId)
        .createSignedUrl(storagePath, expiresInSeconds);
  }

  Future<void> deleteMedicalDocument({
    required String recordId,
    required String bucketId,
    required String storagePath,
  }) async {
    await _client.storage.from(bucketId).remove([storagePath]);
    await _client.from('medical_records').delete().eq('id', recordId);
  }
}
