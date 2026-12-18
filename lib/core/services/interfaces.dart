import 'package:dio/dio.dart';

/// Supported medical document storage upload states.
enum UploadStage {
  idle,
  validating,
  stagingLocally,
  readyLocalDemo,
  error,
}

/// Progress update emitted by [DocumentStorageService].
class DocumentUploadProgress {
  const DocumentUploadProgress({
    required this.stage,
    required this.progress,
    this.message,
    this.error,
  });

  final UploadStage stage;
  final double progress;
  final String? message;
  final String? error;
}

/// Abstract storage contract so Supabase Storage, S3, or private clinical
/// storage can be plugged in without touching UI or Care Board logic.
abstract class DocumentStorageService {
  Stream<DocumentUploadProgress> stageOrUploadDocument({
    required String documentId,
    required String fileName,
    required int byteSize,
    required String category,
    String? localPath,
  });

  Future<void> deleteDocument({required String documentId});
}

/// Frontend-only local demonstration implementation.
/// Explicitly avoids uploading sensitive medical documents to public services
/// and labels every item as locally staged demonstration data.
class LocalDemoDocumentStorageService implements DocumentStorageService {
  bool simulateTransientFailureOnce = false;

  @override
  Stream<DocumentUploadProgress> stageOrUploadDocument({
    required String documentId,
    required String fileName,
    required int byteSize,
    required String category,
    String? localPath,
  }) async* {
    yield const DocumentUploadProgress(
      stage: UploadStage.validating,
      progress: 0.25,
      message: 'Validating local file metadata...',
    );
    await Future<void>.delayed(const Duration(milliseconds: 280));

    if (simulateTransientFailureOnce) {
      simulateTransientFailureOnce = false;
      yield const DocumentUploadProgress(
        stage: UploadStage.error,
        progress: 0.25,
        error: 'Simulated local validation interruption. Tap Retry to stage again.',
      );
      return;
    }

    yield const DocumentUploadProgress(
      stage: UploadStage.stagingLocally,
      progress: 0.65,
      message: 'Staging encrypted local preview (Demo Only — No Cloud Upload)...',
    );
    await Future<void>.delayed(const Duration(milliseconds: 350));

    yield DocumentUploadProgress(
      stage: UploadStage.readyLocalDemo,
      progress: 1.0,
      message: 'Staged locally for demonstration ($category)',
    );
  }

  @override
  Future<void> deleteDocument({required String documentId}) async {
    await Future<void>.delayed(const Duration(milliseconds: 120));
  }
}

/// Clean interface for future WebRTC signaling and media session control.
abstract class WebRtcSignalingService {
  bool get isConnected;
  Future<void> connectSession({required String consultationRoomId});
  Future<void> setMicrophoneEnabled(bool enabled);
  Future<void> setCameraEnabled(bool enabled);
  Future<void> disconnectSession();
}

/// Demonstration WebRTC signaling stub with realistic async lifecycle.
class DemoWebRtcSignalingService implements WebRtcSignalingService {
  bool _connected = false;
  bool micEnabled = true;
  bool camEnabled = true;

  @override
  bool get isConnected => _connected;

  @override
  Future<void> connectSession({required String consultationRoomId}) async {
    await Future<void>.delayed(const Duration(milliseconds: 250));
    _connected = true;
  }

  @override
  Future<void> setMicrophoneEnabled(bool enabled) async {
    micEnabled = enabled;
  }

  @override
  Future<void> setCameraEnabled(bool enabled) async {
    camEnabled = enabled;
  }

  @override
  Future<void> disconnectSession() async {
    _connected = false;
  }
}

/// Clean interface for the AI team's Sign Language <-> Speech/Text & Sign Kit WebView pipeline.
abstract class SignLanguageAiService {
  String get signKitBridgeUrl;
  Future<void> replayLastUtterance({double speedMultiplier = 1.0});
  Future<void> confirmTranscriptCorrection({
    required String entryId,
    required String correctedText,
  });
}

class DemoSignLanguageAiService implements SignLanguageAiService {
  @override
  String get signKitBridgeUrl => 'about:blank#cedalion-signkit-placeholder';

  @override
  Future<void> replayLastUtterance({double speedMultiplier = 1.0}) async {
    await Future<void>.delayed(
      Duration(milliseconds: (420 / speedMultiplier).round()),
    );
  }

  @override
  Future<void> confirmTranscriptCorrection({
    required String entryId,
    required String correctedText,
  }) async {
    await Future<void>.delayed(const Duration(milliseconds: 120));
  }
}

/// Clean interface for the AI team's MediaPipe body-pointing detection API.
abstract class MediaPipeBodyPointingService {
  Future<String?> detectPointedRegionFromCameraFrame();
}

class DemoMediaPipeBodyPointingService
    implements MediaPipeBodyPointingService {
  @override
  Future<String?> detectPointedRegionFromCameraFrame() async {
    await Future<void>.delayed(const Duration(milliseconds: 550));
    return 'abdomen';
  }
}

/// Firebase-ready gateway abstraction (unconfigured in frontend-only scope).
abstract class FirebaseSyncGateway {
  bool get isConfigured;
  String get statusLabel;
}

class UnconfiguredFirebaseSyncGateway implements FirebaseSyncGateway {
  @override
  bool get isConfigured => false;

  @override
  String get statusLabel => 'Local Demo Mode (Firebase sync pending backend)';
}

/// Pre-configured Dio HTTP client factory ready for AI/RAG/clinical backend APIs.
class CedalionApiClient {
  CedalionApiClient({String baseUrl = 'https://api.cedalion.demo.local'})
      : dio = Dio(
          BaseOptions(
            baseUrl: baseUrl,
            connectTimeout: const Duration(seconds: 10),
            receiveTimeout: const Duration(seconds: 15),
          ),
        );

  final Dio dio;
}
