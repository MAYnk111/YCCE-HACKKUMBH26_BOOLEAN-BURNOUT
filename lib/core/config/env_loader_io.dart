import 'dart:io';
import 'package:flutter_dotenv/flutter_dotenv.dart';

Future<Map<String, String>> loadLocalEnvMap() async {
  try {
    final envFile = File('.env');
    if (await envFile.exists()) {
      await dotenv.load(fileName: '.env');
      return Map<String, String>.from(dotenv.env);
    }
  } catch (_) {}
  return const {};
}
