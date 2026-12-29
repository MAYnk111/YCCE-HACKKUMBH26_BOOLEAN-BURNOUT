import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';
import 'package:cedalion/core/config/app_env.dart';
import 'package:cedalion/core/services/ai_backend_interfaces.dart';
import 'package:cedalion/features/authentication/auth_provider.dart';

void main() {
  group('AppEnv.normalizeSupabaseUrl', () {
    test('strips whitespace, quotes, trailing slashes, and /auth/v1 suffix', () {
      expect(
        AppEnv.normalizeSupabaseUrl('  "https://example.supabase.co/auth/v1/"  '),
        'https://example.supabase.co',
      );
      expect(
        AppEnv.normalizeSupabaseUrl("'https://example.supabase.co///'"),
        'https://example.supabase.co',
      );
      expect(
        AppEnv.normalizeSupabaseUrl('https://example.supabase.co/rest/v1'),
        'https://example.supabase.co',
      );
      expect(
        AppEnv.normalizeSupabaseUrl('https://example.supabase.co'),
        'https://example.supabase.co',
      );
    });
  });

  group('AuthController.formatAuthErrorMessage', () {
    test('explains empty 404 response without leaking credentials', () {
      const exc = AuthException(
        'Received an empty response with status code 404',
        statusCode: '404',
      );
      final msg = AuthController.formatAuthErrorMessage(exc, 'doc@clinic.org');
      expect(msg, contains('HTTP 404'));
      expect(msg, contains('SUPABASE_URL'));
      expect(msg, isNot(contains('sb_publishable_')));
    });

    test('preserves existing rate-limit message', () {
      const exc = AuthException(
        'Email rate limit exceeded',
        statusCode: '429',
        code: 'over_email_send_rate_limit',
      );
      final msg = AuthController.formatAuthErrorMessage(exc, 'doc@clinic.org');
      expect(msg, contains('429'));
    });
  });

  group('FastApiAiGateway.formatApiError', () {
    test('extracts Cedalion structured 422 validation errors', () {
      final opts = RequestOptions(path: '/api/v1/agents/process-consultation');
      final dioErr = DioException(
        requestOptions: opts,
        type: DioExceptionType.badResponse,
        response: Response(
          requestOptions: opts,
          statusCode: 422,
          data: {
            'error_code': 'REQUEST_VALIDATION_ERROR',
            'message': 'Request payload failed validation.',
            'details': {
              'errors': [
                {
                  'loc': ['body', 'patient_id'],
                  'msg': 'String should have at least 1 character',
                },
              ],
            },
          },
        ),
      );
      final msg = FastApiAiGateway.formatApiError(dioErr);
      expect(msg, contains('Validation error (422)'));
      expect(msg, contains('body.patient_id'));
      expect(msg, contains('at least 1 character'));
    });

    test('formats connection timeout and receive timeout cleanly', () {
      final opts = RequestOptions(path: '/api/v1/agents/process-consultation');
      final connErr = DioException(
        requestOptions: opts,
        type: DioExceptionType.connectionTimeout,
      );
      expect(
        FastApiAiGateway.formatApiError(connErr),
        contains('timed out'),
      );
      final recvErr = DioException(
        requestOptions: opts,
        type: DioExceptionType.receiveTimeout,
      );
      expect(
        FastApiAiGateway.formatApiError(recvErr),
        contains('too long to respond'),
      );
    });
  });

  group('FastApiAiGateway.processConsultationWithAgent validation', () {
    test('throws ArgumentError on missing patient_id or empty segments', () async {
      final gw = FastApiAiGateway(
        httpBaseUrl: 'http://127.0.0.1:18769',
        wsBaseUrl: 'ws://127.0.0.1:18769/api/v1/ai/ws',
      );
      await expectLater(
        () => gw.processConsultationWithAgent(
          consultationId: 'c1',
          patientId: '',
          doctorId: 'd1',
          transcriptSegments: const [
            {'segment_id': 's1', 'speaker': 'doctor', 'text': 'Hello'},
          ],
        ),
        throwsA(isA<ArgumentError>()),
      );
      await expectLater(
        () => gw.processConsultationWithAgent(
          consultationId: 'c1',
          patientId: 'p1',
          doctorId: 'd1',
          transcriptSegments: const [],
        ),
        throwsA(isA<ArgumentError>()),
      );
    });
  });
}
