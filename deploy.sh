#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_DIR="${FIRSTGEAR_ENV_DIR:-${ROOT_DIR}/deploy/env}"
STATE_DIR="${FIRSTGEAR_STATE_DIR:-${ROOT_DIR}/.deploy}"
PID_DIR="${STATE_DIR}/pids"
LOG_DIR="${STATE_DIR}/logs"

MORTH_HOST="${MORTH_HOST:-127.0.0.1}"
MORTH_PORT="${MORTH_PORT:-5013}"
BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-5014}"
FRONTEND_HOST="${FRONTEND_HOST:-127.0.0.1}"
FRONTEND_PORT="${FRONTEND_PORT:-5015}"

mkdir -p "${PID_DIR}" "${LOG_DIR}" "${ENV_DIR}"

log_info() { printf '[firstgear] %s\n' "$*"; }
log_err() { printf '[firstgear] ERROR: %s\n' "$*" >&2; }

require_cmd() {
  local cmd="$1"
  local hint="$2"
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    log_err "Missing required command '${cmd}'. ${hint}"
    exit 1
  fi
}

check_prereqs() {
  require_cmd python3 "Install Python 3.12+ (e.g. sudo dnf install python3 or sudo apt install python3)."
  require_cmd uv "Install uv: curl -LsSf https://astral.sh/uv/install.sh | sh"
  require_cmd node "Install Node.js 20+ (e.g. via nvm or distro packages)."
  require_cmd npm "Install npm alongside Node.js 20+."
  require_cmd openssl "Install OpenSSL for secret generation."
  require_cmd pg_dump "Install PostgreSQL client tools (e.g. postgresql-client / postgresql)."

  local node_major
  node_major="$(node -p "process.versions.node.split('.')[0]")"
  if [[ "${node_major}" -lt 20 ]]; then
    log_err "Node.js 20+ is required (found $(node -v))."
    exit 1
  fi

  local py_ok
  py_ok="$(python3 -c 'import sys; print(int(sys.version_info >= (3, 12)))')"
  if [[ "${py_ok}" != "1" ]]; then
    log_err "Python 3.12+ is required (found $(python3 --version))."
    exit 1
  fi
}

ensure_env_files() {
  for name in backend frontend morth; do
    local target="${ENV_DIR}/${name}.env"
    local template="${ROOT_DIR}/deploy/env/${name}.env.example"
    if [[ ! -f "${target}" ]]; then
      cp "${template}" "${target}"
      chmod 600 "${target}"
      log_info "Created ${target} from template (mode 600). Review and update credentials before production start."
    else
      chmod 600 "${target}"
    fi
  done

  if grep -q 'JWT_SECRET_KEY=replace-with' "${ENV_DIR}/backend.env"; then
    local generated_jwt
    generated_jwt="$(openssl rand -hex 32)"
    python3 -c '
import pathlib, sys
p = pathlib.Path(sys.argv[1])
s = p.read_text()
s = s.replace("JWT_SECRET_KEY=replace-with-openssl-rand-hex-32-secret", f"JWT_SECRET_KEY={sys.argv[2]}")
p.write_text(s)
' "${ENV_DIR}/backend.env" "${generated_jwt}"
    chmod 600 "${ENV_DIR}/backend.env"
    log_info "Generated strong JWT_SECRET_KEY in ${ENV_DIR}/backend.env."
  fi
}

load_env_file() {
  local file="$1"
  if [[ ! -f "${file}" ]]; then
    log_err "Missing environment file: ${file}. Run './deploy.sh setup' first."
    exit 1
  fi
  eval "$(python3 -c '
import pathlib, shlex, sys
for raw in pathlib.Path(sys.argv[1]).read_text().splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    k = k.strip()
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("\"", "\x27"):
        v = v[1:-1]
    print(f"export {k}={shlex.quote(v)}")
' "${file}")"
}

port_in_use() {
  local host="$1"
  local port="$2"
  python3 -c '
import socket, sys
s = socket.socket()
s.settimeout(0.5)
try:
    s.connect((sys.argv[1], int(sys.argv[2])))
    sys.exit(0)
except OSError:
    sys.exit(1)
finally:
    s.close()
' "${host}" "${port}"
}

check_ports_free() {
  local svc host port
  for spec in "morth:${MORTH_HOST}:${MORTH_PORT}" "backend:${BACKEND_HOST}:${BACKEND_PORT}" "frontend:${FRONTEND_HOST}:${FRONTEND_PORT}"; do
    IFS=: read -r svc host port <<< "${spec}"
    if port_in_use "${host}" "${port}"; then
      log_err "Port ${host}:${port} (allocated for ${svc}) is already in use. Stop the existing FirstGear service or free the port without killing unrelated apps."
      exit 1
    fi
  done
}

check_postgres() {
  load_env_file "${ENV_DIR}/backend.env"
  if [[ -z "${DATABASE_URL:-}" || "${DATABASE_URL}" == *"REPLACE_WITH_STRONG_DB_PASSWORD"* ]]; then
    log_err "Update DATABASE_URL in ${ENV_DIR}/backend.env with your deployment database credentials."
    exit 1
  fi
  "${ROOT_DIR}/backend/.venv/bin/python" -c '
import os, sys
import psycopg
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
try:
    with psycopg.connect(url, connect_timeout=5) as conn:
        conn.execute("SELECT 1")
except Exception as exc:
    print(f"PostgreSQL connection failed: {exc}", file=sys.stderr)
    sys.exit(1)
'
  log_info "PostgreSQL connectivity verified."
}

wait_http() {
  local url="$1"
  local name="$2"
  local timeout="${3:-30}"
  local elapsed=0
  while (( elapsed < timeout )); do
    if python3 -c '
import sys, urllib.request
try:
    with urllib.request.urlopen(sys.argv[1], timeout=2) as r:
        sys.exit(0 if 200 <= r.status < 400 else 1)
except Exception:
    sys.exit(1)
' "${url}"; then
      return 0
    fi
    sleep 1
    ((elapsed += 1))
  done
  log_err "${name} failed health check at ${url} within ${timeout}s."
  return 1
}

pid_running() {
  local pid_file="$1"
  [[ -f "${pid_file}" ]] || return 1
  local pid
  pid="$(cat "${pid_file}")"
  [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null
}

stop_service() {
  local name="$1"
  local pid_file="${PID_DIR}/${name}.pid"
  if ! pid_running "${pid_file}"; then
    rm -f "${pid_file}"
    return 0
  fi
  local pid
  pid="$(cat "${pid_file}")"
  log_info "Stopping ${name} (PID ${pid})..."
  kill -TERM "${pid}" 2>/dev/null || true
  local i=0
  while kill -0 "${pid}" 2>/dev/null && (( i < 15 )); do
    sleep 1
    ((i += 1))
  done
  if kill -0 "${pid}" 2>/dev/null; then
    kill -KILL "${pid}" 2>/dev/null || true
  fi
  rm -f "${pid_file}"
}

cmd_setup() {
  check_prereqs
  ensure_env_files

  log_info "Installing pinned Mock MoRTH dependencies..."
  (cd "${ROOT_DIR}/services/mock-morth" && uv sync --frozen)

  log_info "Installing pinned Backend dependencies..."
  (cd "${ROOT_DIR}/backend" && uv sync --frozen)

  log_info "Installing Frontend dependencies via package-lock.json..."
  (cd "${ROOT_DIR}/frontend" && npm ci)

  load_env_file "${ENV_DIR}/backend.env"
  local storage_path="${STORAGE_DIR:-${ROOT_DIR}/backend/.uploads}"
  mkdir -p "${storage_path}"
  chmod 750 "${storage_path}"

  check_postgres
  cmd_migrate
  cmd_build
  log_info "Setup complete."
}

cmd_build() {
  load_env_file "${ENV_DIR}/frontend.env"
  log_info "Building Next.js production bundle..."
  (cd "${ROOT_DIR}/frontend" && npm run build)
  log_info "Frontend production build complete."
}

cmd_migrate() {
  load_env_file "${ENV_DIR}/backend.env"
  local has_tables
  has_tables="$("${ROOT_DIR}/backend/.venv/bin/python" -c '
import os, psycopg
url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://", 1)
with psycopg.connect(url, connect_timeout=5) as conn:
    cur = conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = '\''public'\''")
    print(cur.fetchone()[0])
')"
  if [[ "${has_tables}" -gt 0 ]]; then
    log_info "Existing tables detected (${has_tables}); creating pre-migration backup..."
    cmd_backup
  fi
  log_info "Running Alembic migrations..."
  (cd "${ROOT_DIR}/backend" && DATABASE_URL="${DATABASE_URL}" .venv/bin/alembic upgrade head)
  log_info "Migrations applied."
}

cmd_seed_demo() {
  load_env_file "${ENV_DIR}/backend.env"
  local with_ext="false"
  if [[ "${1:-}" == "--with-extensions" ]]; then
    with_ext="true"
  fi
  log_info "Seeding standard FirstGear demonstration dataset..."
  (cd "${ROOT_DIR}/backend" && .venv/bin/python -m app.demo_seed)
  if [[ "${with_ext}" == "true" ]]; then
    log_info "Seeding FirstGear Driving Academy (extensions) dataset..."
    (cd "${ROOT_DIR}/backend" && .venv/bin/python -m app.scripts.seed_extensions_demo)
  fi
  log_info "Demo seeding complete."
}

cmd_start() {
  check_postgres
  check_ports_free

  log_info "Starting Mock MoRTH on ${MORTH_HOST}:${MORTH_PORT}..."
  (
    load_env_file "${ENV_DIR}/morth.env"
    cd "${ROOT_DIR}/services/mock-morth"
    nohup .venv/bin/uvicorn app.main:app --host "${MORTH_HOST}" --port "${MORTH_PORT}" --workers 1 \
      > "${LOG_DIR}/morth.log" 2>&1 &
    echo $! > "${PID_DIR}/morth.pid"
  )
  wait_http "http://${MORTH_HOST}:${MORTH_PORT}/health" "Mock MoRTH" 25

  log_info "Starting FastAPI backend on ${BACKEND_HOST}:${BACKEND_PORT}..."
  (
    load_env_file "${ENV_DIR}/backend.env"
    cd "${ROOT_DIR}/backend"
    nohup .venv/bin/uvicorn app.main:app --host "${BACKEND_HOST}" --port "${BACKEND_PORT}" \
      --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1 \
      > "${LOG_DIR}/backend.log" 2>&1 &
    echo $! > "${PID_DIR}/backend.pid"
  )
  wait_http "http://${BACKEND_HOST}:${BACKEND_PORT}/health" "FastAPI backend" 30

  log_info "Starting Scheduling & Recovery worker..."
  (
    load_env_file "${ENV_DIR}/backend.env"
    cd "${ROOT_DIR}/backend"
    nohup .venv/bin/python -m app.worker --interval 30 \
      > "${LOG_DIR}/worker.log" 2>&1 &
    echo $! > "${PID_DIR}/worker.pid"
  )

  log_info "Starting Next.js production server on ${FRONTEND_HOST}:${FRONTEND_PORT}..."
  (
    load_env_file "${ENV_DIR}/frontend.env"
    cd "${ROOT_DIR}/frontend"
    nohup ./node_modules/.bin/next start -H "${FRONTEND_HOST}" -p "${FRONTEND_PORT}" \
      > "${LOG_DIR}/frontend.log" 2>&1 &
    echo $! > "${PID_DIR}/frontend.pid"
  )
  wait_http "http://${FRONTEND_HOST}:${FRONTEND_PORT}/login" "Next.js frontend" 35

  log_info "All FirstGear services are running and healthy."
}

cmd_stop() {
  stop_service frontend
  stop_service worker
  stop_service backend
  stop_service morth
  log_info "FirstGear-managed services stopped."
}

cmd_restart() {
  cmd_stop
  cmd_start
}

cmd_status() {
  for svc in morth backend worker frontend; do
    if pid_running "${PID_DIR}/${svc}.pid"; then
      printf '%-10s RUNNING (PID %s)\n' "${svc}" "$(cat "${PID_DIR}/${svc}.pid")"
    else
      printf '%-10s STOPPED\n' "${svc}"
    fi
  done
}

cmd_health() {
  local ok=0
  check_postgres || ok=1
  wait_http "http://${MORTH_HOST}:${MORTH_PORT}/health" "Mock MoRTH" 5 || ok=1
  wait_http "http://${BACKEND_HOST}:${BACKEND_PORT}/health" "FastAPI backend" 5 || ok=1
  wait_http "http://${FRONTEND_HOST}:${FRONTEND_PORT}/login" "Next.js frontend" 5 || ok=1
  if [[ "${ok}" -eq 0 ]]; then
    log_info "Health checks PASSED (PostgreSQL, Mock MoRTH, Backend, Frontend)."
  else
    log_err "One or more health checks FAILED."
    exit 1
  fi
}

redact_stream() {
  sed -E \
    -e 's/(Bearer )[A-Za-z0-9._-]+/\1[REDACTED]/g' \
    -e 's/(JWT_SECRET_KEY|RESEND_API_KEY|RAZORPAY_KEY_SECRET|RAZORPAY_WEBHOOK_SECRET)=([^[:space:]]+)/\1=[REDACTED]/g' \
    -e 's|(postgresql(\+psycopg)?://[^:]+:)[^@]+(@)|\1[REDACTED]\3|g'
}

cmd_logs() {
  local target="${1:-all}"
  local follow="${2:-}"
  local files=()
  case "${target}" in
    frontend|backend|morth|worker) files=("${LOG_DIR}/${target}.log") ;;
    all) files=("${LOG_DIR}/morth.log" "${LOG_DIR}/backend.log" "${LOG_DIR}/worker.log" "${LOG_DIR}/frontend.log") ;;
    *) log_err "Unknown log target '${target}'. Use frontend|backend|morth|worker|all."; exit 1 ;;
  esac
  for f in "${files[@]}"; do touch "${f}"; done
  if [[ "${follow}" == "-f" || "${follow}" == "--follow" ]]; then
    tail -n 100 -f "${files[@]}" | redact_stream
  else
    tail -n 100 "${files[@]}" | redact_stream
  fi
}

cmd_backup() {
  load_env_file "${ENV_DIR}/backend.env"
  local storage_path="${STORAGE_DIR:-${ROOT_DIR}/backend/.uploads}"
  DATABASE_URL="${DATABASE_URL}" \
  STORAGE_DIR="${storage_path}" \
  BACKUP_DIR="${BACKUP_DIR:-${ROOT_DIR}/backups}" \
  "${ROOT_DIR}/scripts/backup.sh"
}

cmd_update() {
  log_info "Pulling latest commits on current branch..."
  git -C "${ROOT_DIR}" pull --ff-only
  (cd "${ROOT_DIR}/services/mock-morth" && uv sync --frozen)
  (cd "${ROOT_DIR}/backend" && uv sync --frozen)
  (cd "${ROOT_DIR}/frontend" && npm ci)
  cmd_migrate
  cmd_build
  cmd_restart
}

case "${1:-}" in
  setup) cmd_setup ;;
  build) cmd_build ;;
  start) cmd_start ;;
  stop) cmd_stop ;;
  restart) cmd_restart ;;
  status) cmd_status ;;
  logs) shift; cmd_logs "${@}" ;;
  migrate) cmd_migrate ;;
  seed-demo) shift; cmd_seed_demo "${@}" ;;
  health) cmd_health ;;
  backup) cmd_backup ;;
  update) cmd_update ;;
  *)
    cat <<EOF
Usage: ./deploy.sh <command>
Commands:
  setup                          Validate tools, create env files, install deps, migrate, and build
  build                          Build Next.js production bundle
  start                          Start PostgreSQL-verified MoRTH, Backend, Worker, and Frontend
  stop                           Stop FirstGear-managed processes only
  restart                        Restart FirstGear-managed services
  status                         Show PID status of FirstGear services
  logs [service] [--follow|-f]   Show redacted logs (frontend|backend|morth|worker|all)
  migrate                        Backup populated DB and run Alembic migrations
  seed-demo [--with-extensions]  Explicitly seed demonstration data (never auto-run)
  health                         Run health probes for PostgreSQL, MoRTH, Backend, and Frontend
  backup                         Create PostgreSQL + document storage backup
  update                         Pull branch, install deps, migrate, rebuild, and restart
EOF
    exit 1
    ;;
esac
