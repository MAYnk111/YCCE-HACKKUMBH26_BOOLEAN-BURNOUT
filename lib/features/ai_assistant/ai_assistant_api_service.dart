import 'package:dio/dio.dart';

/// Exact 24 trained keywords in `sign_ds_isolated_p1_to_p2.pt`.
const List<String> kSignDsVocab = [
  'cold',
  'cough',
  'doctor',
  'fever',
  'food',
  'head',
  'headache',
  'hello',
  'high',
  'low',
  'no',
  'pain',
  'repeat',
  'sleep',
  'sorry',
  'stomach_ache',
  'stop',
  'thank_you',
  'today',
  'tomorrow',
  'vomiting',
  'water',
  'yes',
  'yesterday',
];

class AiBufferItem {
  const AiBufferItem({
    required this.itemId,
    required this.keyword,
    required this.confidence,
    required this.source,
    this.originalKeyword,
  });

  final String itemId;
  final String keyword;
  final double confidence;
  final String source; // "auto" | "manual" | "corrected"
  final String? originalKeyword;

  String get badgeLabel =>
      source == 'corrected' ? 'edited' : (source == 'manual' ? 'manual' : 'auto');

  factory AiBufferItem.fromJson(Map<String, dynamic> json) => AiBufferItem(
        itemId: (json['item_id'] ?? '').toString(),
        keyword: (json['keyword'] ?? '').toString(),
        confidence: (json['confidence'] as num?)?.toDouble() ?? 1.0,
        source: (json['source'] ?? 'auto').toString(),
        originalKeyword: json['original_keyword']?.toString(),
      );
}

class AiComposedSentence {
  const AiComposedSentence({
    required this.sentence,
    required this.compositionMethod,
    required this.context,
    required this.ambiguous,
    required this.sourceKeywords,
    this.clarificationPrompt,
    this.llmUsed = false,
    this.llmProvider,
  });

  final String sentence;
  final String compositionMethod; // "rule" | "llm" | "clarification_required"
  final String context;
  final bool ambiguous;
  final List<String> sourceKeywords;
  final String? clarificationPrompt;
  final bool llmUsed;
  final String? llmProvider;

  factory AiComposedSentence.fromJson(Map<String, dynamic> json) =>
      AiComposedSentence(
        sentence: (json['sentence'] ?? '').toString(),
        compositionMethod:
            (json['composition_method'] ?? json['method'] ?? 'rule').toString(),
        context: (json['context'] ?? 'general').toString(),
        ambiguous: json['ambiguous'] == true,
        sourceKeywords: (json['source_keywords'] as List?)
                ?.map((e) => e.toString())
                .toList() ??
            const [],
        clarificationPrompt: json['clarification_prompt']?.toString(),
        llmUsed: json['llm_used'] == true,
        llmProvider: json['llm_provider']?.toString(),
      );
}

class AiBufferSyncResponse {
  const AiBufferSyncResponse({
    required this.buffer,
    required this.undoAvailable,
    this.composed,
  });

  final List<AiBufferItem> buffer;
  final int undoAvailable;
  final AiComposedSentence? composed;

  factory AiBufferSyncResponse.fromJson(Map<String, dynamic> json) =>
      AiBufferSyncResponse(
        buffer: (json['buffer'] as List?)
                ?.whereType<Map>()
                .map((e) => AiBufferItem.fromJson(Map<String, dynamic>.from(e)))
                .toList() ??
            const [],
        undoAvailable: (json['undo_available'] as num?)?.toInt() ?? 0,
        composed: json['composed'] is Map
            ? AiComposedSentence.fromJson(
                Map<String, dynamic>.from(json['composed'] as Map),
              )
            : null,
      );
}

class AiIslStep {
  const AiIslStep({
    required this.gloss,
    required this.available,
    required this.stepKind,
    required this.sourceWord,
    this.letter,
    this.letterIndex,
    this.wordLength,
    this.pauseAfterMs = 220,
  });

  final String gloss;
  final bool available;
  final String stepKind; // "word" | "alphabet" | "caption_only"
  final String sourceWord;
  final String? letter;
  final int? letterIndex;
  final int? wordLength;
  final int pauseAfterMs;

  factory AiIslStep.fromJson(Map<String, dynamic> json) => AiIslStep(
        gloss: (json['gloss'] ?? '').toString(),
        available: json['available'] == true,
        stepKind: (json['step_kind'] ?? 'word').toString(),
        sourceWord: (json['source_word'] ?? json['gloss'] ?? '').toString(),
        letter: json['letter']?.toString(),
        letterIndex: (json['letter_index'] as num?)?.toInt(),
        wordLength: (json['word_length'] as num?)?.toInt(),
        pauseAfterMs: (json['pause_after_ms'] as num?)?.toInt() ?? 220,
      );
}

class AiIslPlan {
  const AiIslPlan({
    required this.captionText,
    required this.wordAnimCount,
    required this.fingerspelledWordCount,
    required this.fingerspelledLetterCount,
    required this.coverageRatio,
    required this.honestNotice,
    required this.steps,
    this.rawPlaybackPlan,
  });

  final String captionText;
  final int wordAnimCount;
  final int fingerspelledWordCount;
  final int fingerspelledLetterCount;
  final double coverageRatio;
  final String honestNotice;
  final List<AiIslStep> steps;
  final Map<String, dynamic>? rawPlaybackPlan;

  factory AiIslPlan.fromJson(Map<String, dynamic> json) {
    final planMap = json['playback_plan'] is Map
        ? Map<String, dynamic>.from(json['playback_plan'] as Map)
        : null;
    return AiIslPlan(
      captionText: (json['caption_text'] ?? '').toString(),
      wordAnimCount: (json['word_anim_count'] as num?)?.toInt() ?? 0,
      fingerspelledWordCount:
          (json['fingerspelled_word_count'] as num?)?.toInt() ?? 0,
      fingerspelledLetterCount:
          (json['fingerspelled_letter_count'] as num?)?.toInt() ?? 0,
      coverageRatio: (json['coverage_ratio'] as num?)?.toDouble() ?? 0.0,
      honestNotice: (json['honest_notice'] ?? '').toString(),
      steps: (planMap?['steps'] as List?)
              ?.whereType<Map>()
              .map((e) => AiIslStep.fromJson(Map<String, dynamic>.from(e)))
              .toList() ??
          const [],
      rawPlaybackPlan: planMap,
    );
  }
}

class AiAssistantMessage {
  const AiAssistantMessage({
    required this.role,
    required this.text,
    this.stage,
    this.inputMode,
    this.provider,
    this.latencyMs,
    this.sourceKeywords = const [],
    this.islGlosses = const [],
  });

  final String role; // "assistant" | "patient"
  final String text;
  final String? stage;
  final String? inputMode;
  final String? provider;
  final double? latencyMs;
  final List<String> sourceKeywords;
  final List<String> islGlosses;

  factory AiAssistantMessage.fromJson(Map<String, dynamic> json) =>
      AiAssistantMessage(
        role: (json['role'] ?? 'assistant').toString(),
        text: (json['text'] ?? '').toString(),
        stage: json['stage']?.toString(),
        inputMode: json['input_mode']?.toString(),
        provider: json['provider']?.toString(),
        latencyMs: (json['latency_ms'] as num?)?.toDouble(),
        sourceKeywords: (json['source_keywords'] as List?)
                ?.map((e) => e.toString())
                .toList() ??
            const [],
        islGlosses: (json['isl_glosses'] as List?)
                ?.map((e) => e.toString())
                .toList() ??
            const [],
      );
}

class AiAssistantTurnResponse {
  const AiAssistantTurnResponse({
    required this.reply,
    required this.stage,
    required this.emergencyAlert,
    required this.provider,
    required this.latencyMs,
    this.islPlan,
  });

  final String reply;
  final String stage;
  final bool emergencyAlert;
  final String provider;
  final double latencyMs;
  final AiIslPlan? islPlan;

  factory AiAssistantTurnResponse.fromJson(Map<String, dynamic> json) =>
      AiAssistantTurnResponse(
        reply: (json['reply'] ?? '').toString(),
        stage: (json['stage'] ?? '').toString(),
        emergencyAlert: json['emergency_alert'] == true,
        provider: (json['provider'] ?? 'intake_state_machine').toString(),
        latencyMs: (json['latency_ms'] as num?)?.toDouble() ?? 0.0,
        islPlan: json['isl_plan'] is Map
            ? AiIslPlan.fromJson(
                Map<String, dynamic>.from(json['isl_plan'] as Map),
              )
            : null,
      );
}

class AiLlmStatus {
  const AiLlmStatus({
    required this.qwenModelName,
    required this.qwenWeightsPresent,
    required this.qwenLoaded,
    required this.geminiModel,
    required this.geminiConfigured,
  });

  final String qwenModelName;
  final bool qwenWeightsPresent;
  final bool qwenLoaded;
  final String geminiModel;
  final bool geminiConfigured;

  factory AiLlmStatus.fromJson(Map<String, dynamic> json) => AiLlmStatus(
        qwenModelName: (json['qwen_model_name'] ?? 'Qwen2.5-3B-Instruct').toString(),
        qwenWeightsPresent: json['qwen_weights_present'] == true,
        qwenLoaded: json['qwen_loaded'] == true,
        geminiModel: (json['gemini_model'] ?? 'gemini').toString(),
        geminiConfigured: json['gemini_configured'] == true,
      );
}

/// Native Flutter client reusing existing `/api/v1/ai/assistant` and `/api/v1/ai/recognize/sign-ds/stream` APIs.
class AiAssistantApiService {
  AiAssistantApiService({required String baseUrl, Dio? dio})
      : _baseUrl = baseUrl.replaceAll(RegExp(r'/+$'), ''),
        _dio = dio ??
            Dio(
              BaseOptions(
                connectTimeout: const Duration(seconds: 10),
                receiveTimeout: const Duration(seconds: 25),
              ),
            );

  final String _baseUrl;
  final Dio _dio;

  String get _assistantBase => '$_baseUrl/api/v1/ai/assistant';
  String get _bufferBase => '$_baseUrl/api/v1/ai/recognize/sign-ds/stream/buffer';

  Future<AiLlmStatus> fetchLlmStatus() async {
    final res = await _dio.get('$_assistantBase/llm-status');
    return AiLlmStatus.fromJson(Map<String, dynamic>.from(res.data as Map));
  }

  Future<Map<String, dynamic>> startSession({
    required String patientId,
    required String sessionId,
    bool consentMic = false,
    bool consentCam = false,
  }) async {
    final res = await _dio.post(
      '$_assistantBase/sessions',
      data: {
        'patient_id': patientId,
        'session_id': sessionId,
        'consent_mic': consentMic,
        'consent_cam': consentCam,
      },
    );
    return Map<String, dynamic>.from(res.data as Map);
  }

  Future<AiAssistantTurnResponse> sendMessage({
    required String sessionId,
    required String text,
    String inputMode = 'text',
    List<String> sourceKeywords = const [],
    bool useLlm = false,
  }) async {
    final res = await _dio.post(
      '$_assistantBase/sessions/$sessionId/message',
      data: {
        'text': text,
        'input_mode': inputMode,
        'source_keywords': sourceKeywords,
        'use_llm': useLlm,
      },
    );
    return AiAssistantTurnResponse.fromJson(
      Map<String, dynamic>.from(res.data as Map),
    );
  }

  Future<Map<String, dynamic>> endAndGenerateMemo(String sessionId) async {
    final res = await _dio.post('$_assistantBase/sessions/$sessionId/end-and-memo');
    return Map<String, dynamic>.from(res.data as Map);
  }

  Future<Map<String, dynamic>> submitMemo(String memoId) async {
    final res = await _dio.post('$_assistantBase/memos/$memoId/submit');
    return Map<String, dynamic>.from(res.data as Map);
  }

  Future<AiBufferSyncResponse> fetchBuffer({
    required String sessionId,
    String doctorQuestion = '',
  }) async {
    final res = await _dio.get(
      _bufferBase,
      queryParameters: {
        'session_id': sessionId,
        'doctor_question': doctorQuestion,
      },
    );
    return AiBufferSyncResponse.fromJson(Map<String, dynamic>.from(res.data as Map));
  }

  Future<AiBufferSyncResponse> addManualKeyword({
    required String sessionId,
    required String keyword,
    String doctorQuestion = '',
  }) async {
    final res = await _dio.post(
      '$_bufferBase/add',
      data: {
        'session_id': sessionId,
        'keyword': keyword,
        'doctor_question': doctorQuestion,
      },
    );
    return AiBufferSyncResponse.fromJson(Map<String, dynamic>.from(res.data as Map));
  }

  Future<AiBufferSyncResponse> deleteBufferItem({
    required String sessionId,
    required String itemId,
    String doctorQuestion = '',
  }) async {
    final res = await _dio.delete(
      '$_bufferBase/$itemId',
      queryParameters: {
        'session_id': sessionId,
        'doctor_question': doctorQuestion,
      },
    );
    return AiBufferSyncResponse.fromJson(Map<String, dynamic>.from(res.data as Map));
  }

  Future<AiBufferSyncResponse> replaceBufferItem({
    required String sessionId,
    required String itemId,
    required String newKeyword,
    String doctorQuestion = '',
  }) async {
    final res = await _dio.patch(
      '$_bufferBase/$itemId',
      data: {
        'session_id': sessionId,
        'new_keyword': newKeyword,
        'doctor_question': doctorQuestion,
      },
    );
    return AiBufferSyncResponse.fromJson(Map<String, dynamic>.from(res.data as Map));
  }

  Future<AiBufferSyncResponse> undoBuffer({
    required String sessionId,
    String doctorQuestion = '',
  }) async {
    final res = await _dio.post(
      '$_bufferBase/undo',
      data: {
        'session_id': sessionId,
        'doctor_question': doctorQuestion,
      },
    );
    return AiBufferSyncResponse.fromJson(Map<String, dynamic>.from(res.data as Map));
  }

  Future<AiBufferSyncResponse> clearBuffer({
    required String sessionId,
    String doctorQuestion = '',
  }) async {
    final res = await _dio.post(
      '$_bufferBase/clear',
      data: {
        'session_id': sessionId,
        'doctor_question': doctorQuestion,
      },
    );
    return AiBufferSyncResponse.fromJson(Map<String, dynamic>.from(res.data as Map));
  }

  Future<Map<String, dynamic>> scheduleAiCall({
    required String patientId,
    required String scheduledAtIso,
    required String purpose,
  }) async {
    final res = await _dio.post(
      '$_assistantBase/calls/schedule',
      data: {
        'patient_id': patientId,
        'scheduled_at': scheduledAtIso,
        'purpose': purpose,
        'patient_approved': true,
      },
    );
    return Map<String, dynamic>.from(res.data as Map);
  }

  Future<void> updateCallStatus(String callId, String status) async {
    await _dio.post(
      '$_assistantBase/calls/$callId/status',
      data: {'status': status},
    );
  }
}
