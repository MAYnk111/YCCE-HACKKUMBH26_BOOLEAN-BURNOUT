# Run Cedalion Flutter Android with automatic .env Supabase config + adb reverse
param(
  [string]$DeviceId = "K7GASWEA4XXKHYTC"
)
$ErrorActionPreference = "Stop"
$flutter = "C:\src\flutter\bin\flutter.bat"
if (-not (Test-Path $flutter)) { $flutter = "flutter" }
if (-not (Test-Path ".env")) { throw ".env file not found at repository root." }
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
if (Test-Path $adb) { & $adb -s $DeviceId reverse tcp:18769 tcp:18769 }
& $flutter run -d $DeviceId --dart-define-from-file=.env --dart-define=FASTAPI_BASE_URL=http://127.0.0.1:18769 --dart-define=FASTAPI_WS_URL=ws://127.0.0.1:18769/api/v1/ai/ws
