#!/usr/bin/env bash
# One-time system setup on Ubuntu 22.04 / 24.04 (or Debian 12) for running without Docker.
#
#   scripts/setup-ubuntu.sh            # then: make env && make install && make infra-native && make migrate && make dev
#
# Installs (with sudo, idempotent):
#   • PostgreSQL $PG_VERSION + pgvector from the official PostgreSQL apt repo (apt.postgresql.org).
#     Ubuntu 22.04's own archive has no pgvector, and HNSW indexes need pgvector >= 0.5.
#     No default cluster is created: scripts/native-infra.sh runs its own on :5433 under data/native/,
#     so an existing Postgres on :5432 is left alone.
#   • redis-server (Ubuntu's service on :6379 is reused by native-infra.sh)
#   • livekit-server (official installer from get.livekit.io → /usr/local/bin)
#   • ffmpeg, libportaudio2 (mic/speakers for `make console`), curl, openssl, build tools
#   • uv (Python toolchain; it fetches Python 3.12 itself) if missing
# Node.js >= 20.9 and pnpm are checked, not installed (pick nvm, NodeSource or your distro's way).
set -euo pipefail

PG_VERSION="${PG_VERSION:-17}"
[[ "$(id -u)" != 0 ]] || { echo "Run as your normal user (sudo is used where needed)."; exit 1; }
command -v apt-get >/dev/null || { echo "This script is for Ubuntu/Debian (apt)."; exit 1; }

step() { printf '\n\033[1m• %s\033[0m\n' "$*"; }

step "base packages"
sudo apt-get update -qq
sudo apt-get install -y -qq ca-certificates curl gnupg lsb-release openssl build-essential ffmpeg libportaudio2 \
  redis-server postgresql-common

step "PostgreSQL $PG_VERSION + pgvector (apt.postgresql.org)"
if ! dpkg -s "postgresql-$PG_VERSION" >/dev/null 2>&1; then
  # Don't let the package create and start a 'main' cluster; ours lives in data/native/postgres.
  sudo sed -i -E 's/^#?\s*create_main_cluster\s*=.*/create_main_cluster = false/' /etc/postgresql-common/createcluster.conf
fi
if [[ ! -f /etc/apt/sources.list.d/pgdg.list && ! -f /etc/apt/sources.list.d/pgdg.sources ]]; then
  sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y
fi
sudo apt-get install -y -qq "postgresql-$PG_VERSION" "postgresql-$PG_VERSION-pgvector"

step "livekit-server"
if command -v livekit-server >/dev/null; then
  echo "already installed: $(livekit-server --version 2>/dev/null | head -1)"
else
  curl -sSL https://get.livekit.io | bash
fi

step "uv"
if command -v uv >/dev/null || [[ -x "$HOME/.local/bin/uv" ]]; then
  echo "already installed"
else
  curl -LsSf https://astral.sh/uv/install.sh | sh
  echo "uv installed to ~/.local/bin — open a new shell or: export PATH=\"\$HOME/.local/bin:\$PATH\""
fi

step "Node.js / pnpm (frontend)"
node_ok=false
if command -v node >/dev/null; then
  IFS=. read -r major minor _ <<<"$(node -v | tr -d v)"
  if (( major > 20 || (major == 20 && minor >= 9) )); then node_ok=true; fi
  echo "node $(node -v)$($node_ok || echo '  ← Next.js 16 needs >= 20.9')"
else
  echo "node not found"
fi
$node_ok || echo "Install Node.js 22 LTS, e.g. via nvm: https://github.com/nvm-sh/nvm"
if command -v pnpm >/dev/null; then echo "pnpm $(pnpm -v)"; else echo "pnpm not found → corepack enable pnpm   (or: npm i -g pnpm)"; fi

if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1; then
  echo; echo "NVIDIA GPU found: faster-whisper picks CUDA automatically (STT_DEVICE=auto). It needs cuBLAS + cuDNN 9"
  echo "for CUDA 12; see https://github.com/SYSTRAN/faster-whisper#gpu if loading fails."
else
  echo; echo "No NVIDIA GPU: speech recognition runs on CPU (int8). It is accurate but slow — measured ~15 s per"
  echo "sentence with large-v3-turbo on a 2-core VM — too slow for live voice. Use an NVIDIA GPU, or a smaller"
  echo "STT_MODEL in .env (e.g. Systran/faster-whisper-small: much faster, less accurate in Vietnamese)."
fi

echo; echo "Done. Next: make env && make install && make infra-native && make migrate && make dev"
