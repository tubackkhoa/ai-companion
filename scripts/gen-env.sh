#!/usr/bin/env bash
# Create .env from .env.example with freshly generated secrets. Never overwrites an existing .env.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -f "$ROOT/.env" ]]; then echo ".env already exists; leaving it alone"; exit 0; fi
rand() { openssl rand -hex "$1"; }
# MLX (Metal) only exists on Apple Silicon; everywhere else use faster-whisper (CUDA if present, else CPU).
STT=()
if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  STT=(-e "s#^STT_ENGINE=mlx_whisper#STT_ENGINE=faster_whisper#"
       -e "s#^STT_MODEL=mlx-community/whisper-large-v3-turbo#STT_MODEL=mobiuslabsgmbh/faster-whisper-large-v3-turbo#")
fi
sed -E ${STT[@]+"${STT[@]}"} \
  -e "s#^APP_SECRET_KEY=change-me#APP_SECRET_KEY=$(rand 32)#" \
  -e "s#^LIVEKIT_API_SECRET=change-me-to-a-32\+-char-secret#LIVEKIT_API_SECRET=$(rand 24)#" \
  -e "s#^INFERENCE_API_KEY=change-me#INFERENCE_API_KEY=$(rand 16)#" \
  "$ROOT/.env.example" >"$ROOT/.env"
chmod 600 "$ROOT/.env"
echo "Wrote .env with generated secrets. Add DEEPSEEK_API_KEY before chatting."
