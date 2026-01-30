$ErrorActionPreference = "Stop"
$repo = "C:\Users\joshu\TalkyTalkBot"
$venv = Join-Path $repo ".venv"
$python = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $python)) {
  throw "Virtual env not found at $venv. Run setup steps in README first."
}

Set-Location $repo
& $python -m ac_voice_chat.ui
