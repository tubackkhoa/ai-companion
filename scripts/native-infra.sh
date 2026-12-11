#!/usr/bin/env bash
# Run the infrastructure (Postgres+pgvector, Redis, LiveKit server) natively, without Docker.
#
#   scripts/native-infra.sh up|down|status|logs
#
# Prerequisites:
#   macOS (Homebrew):   brew install postgresql@18 pgvector redis livekit
#                       (Homebrew's pgvector bottle is built for postgresql@18/@19 only)
#   Ubuntu / Debian:    scripts/setup-ubuntu.sh   (apt: postgresql + postgresql-<v>-pgvector,
#                       redis-server; livekit-server from get.livekit.io)
# Override the Postgres binaries with PG_BIN=/path/to/bin (the directory holding pg_ctl).
# Run as a normal user, not root: initdb refuses to run as root.
#
# Everything lives under data/native/ and listens on the same ports as docker-compose
# (Postgres 5433, Redis 6379, LiveKit 7880/7881 + UDP 50000-50020), so .env works unchanged and
# an existing Postgres on 5432 is never touched. If something already answers on the Redis port it
# is reused instead of starting a second server.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NATIVE="$ROOT/data/native"
LOGS="$NATIVE/logs"
mkdir -p "$LOGS"

# --- read .env (KEY=value, inline " # comments" and surrounding quotes stripped) ----------------
env_get() {
  local key="$1" default="${2:-}" line val
  line="$(grep -E "^${key}=" "$ROOT/.env" 2>/dev/null | tail -1 || true)"
  if [[ -z "$line" ]]; then echo "$default"; return; fi
  val="${line#*=}"
  val="$(sed -E 's/[[:space:]]+#.*$//; s/^"(.*)"$/\1/; s/^'"'"'(.*)'"'"'$/\1/' <<<"$val")"
  echo "${val:-$default}"
}

[[ -f "$ROOT/.env" ]] || { echo "No .env found. Run: cp .env.example .env (or make env)"; exit 1; }

PG_PORT="$(env_get POSTGRES_PORT 5433)"
PG_PASSWORD="$(env_get POSTGRES_PASSWORD companion)"
REDIS_PORT="$(sed -E 's#^redis://[^:/]+:([0-9]+).*#\1#' <<<"$(env_get REDIS_URL redis://localhost:6379/0)")"
LK_KEY="$(env_get LIVEKIT_API_KEY devkey)"
LK_SECRET="$(env_get LIVEKIT_API_SECRET)"
# Address LiveKit advertises to browsers for media (ICE). livekit.yaml says 127.0.0.1 (same machine only).
# On Linux default to the address of the default route, which is the public IP on a droplet/VPS; set
# LIVEKIT_NODE_IP in .env when the server sits behind NAT (e.g. AWS: the elastic/public IP).
LK_NODE_IP="$(env_get LIVEKIT_NODE_IP)"
if [[ -z "$LK_NODE_IP" && "$(uname -s)" == "Linux" ]] && command -v ip >/dev/null 2>&1; then
  LK_NODE_IP="$(ip -4 route get 1.1.1.1 2>/dev/null | sed -nE 's/.* src ([0-9.]+).*/\1/p' | head -1)"
fi

OS="$(uname -s)"
if [[ "$OS" == "Darwin" ]]; then
  PG_HINT="brew install postgresql@18 pgvector"
  REDIS_HINT="brew install redis"
  LK_HINT="brew install livekit"
else
  PG_HINT="sudo apt install postgresql postgresql-<version>-pgvector   (or run scripts/setup-ubuntu.sh)"
  REDIS_HINT="sudo apt install redis-server"
  LK_HINT="curl -sSL https://get.livekit.io | bash   (or run scripts/setup-ubuntu.sh)"
fi

# Newest Postgres install that has pgvector wins: Homebrew postgresql@N, then the Debian/Ubuntu layout
# /usr/lib/postgresql/N/bin (apt and PGDG packages; pg_ctl/initdb are not on PATH there), then PATH.
find_pg_bin() {
  local v prefix dir candidates=()
  if command -v brew >/dev/null 2>&1; then
    for v in 19 18 17 16; do
      prefix="$(brew --prefix "postgresql@$v" 2>/dev/null)" && candidates+=("$prefix/bin")
    done
  fi
  for dir in $(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -t/ -k4 -rn); do candidates+=("$dir"); done
  command -v pg_config >/dev/null 2>&1 && candidates+=("$(pg_config --bindir)")
  local first=""
  for dir in ${candidates[@]+"${candidates[@]}"}; do
    [[ -x "$dir/pg_ctl" ]] || continue
    [[ -n "$first" ]] || first="$dir"
    if [[ -f "$("$dir/pg_config" --sharedir 2>/dev/null)/extension/vector.control" ]] \
       || [[ -f "${dir%/bin}/share/postgresql/extension/vector.control" ]] \
       || [[ -f "/usr/share/postgresql/$(basename "${dir%/bin}")/extension/vector.control" ]]; then
      echo "$dir"; return
    fi
  done
  echo "$first"  # no pgvector anywhere: pick one so the error below names the right version
}
[[ -n "${PG_BIN:-}" ]] || PG_BIN="$(find_pg_bin)"
PGDATA="$NATIVE/postgres"

# bash's /dev/tcp: no dependency on nc (BSD and GNU netcat take different flags)
port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") >/dev/null 2>&1; }
need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing '$1'. Install: $2"; exit 1; }; }

# --- postgres -----------------------------------------------------------------------------------
pg_up() {
  [[ -n "${PG_BIN:-}" && -x "$PG_BIN/pg_ctl" ]] || { echo "Postgres not found. Install: $PG_HINT"; exit 1; }
  [[ "$(id -u)" != 0 ]] || { echo "Run as a normal user: Postgres' initdb refuses to run as root."; exit 1; }
  if [[ ! -f "$PGDATA/PG_VERSION" ]]; then
    echo "• initialising Postgres cluster in $PGDATA"
    local pwfile; pwfile="$(mktemp)"; echo "$PG_PASSWORD" >"$pwfile"
    "$PG_BIN/initdb" -D "$PGDATA" -U companion --pwfile="$pwfile" -A scram-sha-256 -E UTF8 --locale=C >"$LOGS/initdb.log"
    rm -f "$pwfile"
  fi
  if "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
    echo "• postgres already running on :$PG_PORT"
  else
    if port_open "$PG_PORT"; then echo "Port $PG_PORT is busy (docker compose postgres still up?)"; exit 1; fi
    "$PG_BIN/pg_ctl" -D "$PGDATA" -l "$LOGS/postgres.log" -w \
      -o "-p $PG_PORT -k $NATIVE -c listen_addresses=127.0.0.1" start >/dev/null
    echo "• postgres started on :$PG_PORT"
  fi
  export PGPASSWORD="$PG_PASSWORD"
  local psql=("$PG_BIN/psql" -h 127.0.0.1 -p "$PG_PORT" -U companion -v ON_ERROR_STOP=1 -q)
  for db in companion companion_test; do
    if ! "${psql[@]}" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$db'" | grep -q 1; then
      "${psql[@]}" -d postgres -c "CREATE DATABASE $db OWNER companion"
    fi
    if ! "${psql[@]}" -d "$db" -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pgcrypto;" 2>"$LOGS/ext.err"; then
      cat "$LOGS/ext.err"
      echo "pgvector is not available for $("$PG_BIN/postgres" --version) ($PG_BIN)."
      if [[ "$OS" == "Darwin" ]]; then echo "Install: brew install pgvector"
      else echo "Install: sudo apt install postgresql-$("$PG_BIN/pg_config" --version | sed -E 's/[^0-9]*([0-9]+).*/\1/')-pgvector"; fi
      exit 1
    fi
  done
}

pg_down() {
  if [[ -n "${PG_BIN:-}" && -f "$PGDATA/PG_VERSION" ]] && "$PG_BIN/pg_ctl" -D "$PGDATA" status >/dev/null 2>&1; then
    "$PG_BIN/pg_ctl" -D "$PGDATA" -m fast stop >/dev/null && echo "• postgres stopped"
  fi
}

# --- redis --------------------------------------------------------------------------------------
redis_up() {
  if [[ -f "$NATIVE/redis.pid" ]] && kill -0 "$(cat "$NATIVE/redis.pid")" 2>/dev/null; then
    echo "• redis already running on :$REDIS_PORT"; return
  fi
  if port_open "$REDIS_PORT"; then
    echo "• reusing the Redis already listening on :$REDIS_PORT"; return
  fi
  need redis-server "$REDIS_HINT"
  mkdir -p "$NATIVE/redis"
  redis-server --port "$REDIS_PORT" --bind 127.0.0.1 --dir "$NATIVE/redis" --appendonly yes \
    --daemonize yes --pidfile "$NATIVE/redis.pid" --logfile "$LOGS/redis.log"
  echo "• redis started on :$REDIS_PORT"
}

redis_down() {
  if [[ -f "$NATIVE/redis.pid" ]] && kill -0 "$(cat "$NATIVE/redis.pid")" 2>/dev/null; then
    kill "$(cat "$NATIVE/redis.pid")" && rm -f "$NATIVE/redis.pid" && echo "• redis stopped"
  fi
}

# --- livekit ------------------------------------------------------------------------------------
lk_up() {
  if [[ -f "$NATIVE/livekit.pid" ]] && kill -0 "$(cat "$NATIVE/livekit.pid")" 2>/dev/null; then
    echo "• livekit already running on :7880"; return
  fi
  need livekit-server "$LK_HINT"
  [[ -n "$LK_SECRET" ]] || { echo "LIVEKIT_API_SECRET is empty in .env"; exit 1; }
  if port_open 7880; then echo "Port 7880 is busy (docker compose livekit still up?)"; exit 1; fi
  LIVEKIT_KEYS="$LK_KEY: $LK_SECRET" nohup livekit-server --config "$ROOT/infrastructure/livekit/livekit.yaml" \
    --node-ip "${LK_NODE_IP:-127.0.0.1}" >"$LOGS/livekit.log" 2>&1 &
  echo $! >"$NATIVE/livekit.pid"
  for _ in $(seq 1 20); do port_open 7880 && break; sleep 0.25; done
  port_open 7880 || { echo "livekit-server failed to start, see $LOGS/livekit.log"; exit 1; }
  echo "• livekit started on :7880 (media advertised on ${LK_NODE_IP:-127.0.0.1}, UDP 50000-50020 / TCP 7881)"
}

lk_down() {
  if [[ -f "$NATIVE/livekit.pid" ]] && kill -0 "$(cat "$NATIVE/livekit.pid")" 2>/dev/null; then
    kill "$(cat "$NATIVE/livekit.pid")" && rm -f "$NATIVE/livekit.pid" && echo "• livekit stopped"
  fi
}

status() {
  for svc in "postgres:$PG_PORT" "redis:$REDIS_PORT" "livekit:7880"; do
    if port_open "${svc#*:}"; then echo "✓ ${svc%%:*} :${svc#*:}"; else echo "✗ ${svc%%:*} :${svc#*:}"; fi
  done
}

case "${1:-up}" in
  up) pg_up; redis_up; lk_up; status ;;
  down) lk_down; redis_down; pg_down ;;
  status) status ;;
  logs) tail -n 50 -f "$LOGS"/*.log ;;
  *) echo "usage: $0 up|down|status|logs"; exit 2 ;;
esac
