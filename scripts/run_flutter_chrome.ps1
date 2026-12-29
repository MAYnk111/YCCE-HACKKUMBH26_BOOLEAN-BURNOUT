# Run Cedalion Flutter Web (Chrome) with automatic .env Supabase config
$ErrorActionPreference = "Stop"
$flutter = "C:\src\flutter\bin\flutter.bat"
if (-not (Test-Path $flutter)) { $flutter = "flutter" }
if (-not (Test-Path ".env")) { throw ".env file not found at repository root." }
& $flutter run -d chrome --web-port 8080 --dart-define-from-file=.env --dart-define=FASTAPI_BASE_URL=http://127.0.0.1:18769 --dart-define=FASTAPI_WS_URL=ws://127.0.0.1:18769/api/v1/ai/ws
