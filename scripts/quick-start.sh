#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="${ROOT_DIR}/.run/logs"
FRONTEND_DIR="${ROOT_DIR}/frontend"
SEGMENTATION_DIR="${ROOT_DIR}/segmentation-service"
ENV_FILE="${ROOT_DIR}/.env.local"

BACKEND_SERVICES=("auth-service" "patient-service" "metric-service" "api-gateway")
BACKEND_PORTS=(8081 8082 8083 8088)
BACKEND_PATHS=("/health" "/health" "/health" "/health")

CLIENT_PORT="${CLIENT_PORT:-5173}"
SEGMENTATION_HOST="${SEGMENTATION_HOST:-127.0.0.1}"
SEGMENTATION_PORT="${SEGMENTATION_PORT:-8099}"
SEGMENTATION_ENV="${SEGMENTATION_ENV:-local}"
SEGMENTATION_BACKEND="${SEGMENTATION_BACKEND:-torch_unet}"
SEGMENTATION_PYTHON_BIN="${SEGMENTATION_PYTHON_BIN:-}"
SEGMENTATION_VENV_DIR="${SEGMENTATION_VENV_DIR:-${SEGMENTATION_DIR}/.venv}"
PYTHON_PACKAGE_INDEX="${PYTHON_PACKAGE_INDEX:-https://pypi.tuna.tsinghua.edu.cn/simple}"

FRONTEND_MODE="dev"
START_SEGMENTATION=true
FORCE_BUILD=false
SKIP_BUILD=false
SKIP_DEPS=false

SEGMENTATION_HOST_PYTHON=""
SEGMENTATION_RUNTIME_PYTHON=""

PIDS=()
NAMES=()

usage() {
  cat <<'EOF'
Usage: scripts/quick-start.sh [options]

Starts every service by default: auth, patient, metric, gateway,
Python segmentation-service and the React client (Vite dev server).

Options:
  --build                    Force rebuild backend distributions, frontend
                             deps/build and segmentation dependencies.
  --skip-build               Never build; fail if artifacts are missing.
  --skip-deps                Do not install/repair Python dependencies.
  --frontend-mode <mode>     dev (default) or preview.
  --without-segmentation     Do not start the Python segmentation-service.
  --segmentation-backend B   torch_unet (default) or mock.
  --segmentation-python P    Python executable used to create the venv (>=3.11).
  --env-file <path>          Environment file to load (default: .env.local).
  -h, --help                 Show this help.

Environment (usually set in .env.local):
  JWT_SECRET, AUTH_DATABASE_*, PATIENT_DATABASE_*, METRIC_DATABASE_*,
  METRIC_REPORT_APPROVAL_REQUIRED, METRIC_APPROVAL_ROLES,
  METRIC_REFERENCE_AUTH_URL, METRIC_SEGMENTATION_SERVICE_ENABLED,
  CLIENT_PORT, SEGMENTATION_HOST, SEGMENTATION_PORT, SEGMENTATION_ENV,
  SEGMENTATION_BACKEND, SEGMENTATION_PYTHON_BIN, SEGMENTATION_VENV_DIR,
  PYTHON_PACKAGE_INDEX
EOF
}

log() {
  printf '[start-all] %s\n' "$*"
}

warn() {
  printf '[start-all] WARNING: %s\n' "$*" >&2
}

fail() {
  printf '[start-all] ERROR: %s\n' "$*" >&2
  exit 1
}

require_cmd() {
  local cmd="$1"
  command -v "${cmd}" >/dev/null 2>&1 || fail "Missing required command: ${cmd}"
}

ensure_port_free() {
  local port="$1"
  local name="$2"
  if command -v lsof >/dev/null 2>&1 && lsof -iTCP:"${port}" -sTCP:LISTEN -t >/dev/null 2>&1; then
    fail "Port ${port} is already in use (${name}). Stop the existing process first."
  fi
}

is_port_open() {
  local port="$1"

  if command -v nc >/dev/null 2>&1; then
    nc -z 127.0.0.1 "${port}" >/dev/null 2>&1
    return $?
  fi

  (echo >"/dev/tcp/127.0.0.1/${port}") >/dev/null 2>&1
}

http_status() {
  local url="$1"
  if command -v curl >/dev/null 2>&1; then
    curl -s -o /dev/null -w '%{http_code}' -m 5 "${url}" 2>/dev/null || true
  else
    echo "000"
  fi
}

cleanup() {
  local code="$?"
  trap - INT TERM EXIT
  if [[ "${#PIDS[@]}" -gt 0 ]]; then
    log "Stopping started processes..."
    kill "${PIDS[@]}" 2>/dev/null || true
    wait "${PIDS[@]}" 2>/dev/null || true
  fi
  exit "${code}"
}

wait_for_port() {
  local name="$1"
  local pid="$2"
  local port="$3"
  local log_file="$4"

  for _ in $(seq 1 90); do
    if is_port_open "${port}"; then
      log "${name} is ready at http://localhost:${port}"
      return 0
    fi
    if ! kill -0 "${pid}" 2>/dev/null; then
      log "${name} exited during startup. Recent logs:"
      tail -n 50 "${log_file}" >&2 || true
      fail "${name} failed to start"
    fi
    sleep 1
  done

  log "${name} startup timed out. Recent logs:"
  tail -n 50 "${log_file}" >&2 || true
  fail "${name} did not become ready on port ${port}"
}

start_process() {
  local name="$1"
  local port="$2"
  local log_file="${LOG_DIR}/${name}.log"
  shift 2

  log "Starting ${name}..."
  "$@" >"${log_file}" 2>&1 &
  local pid="$!"
  PIDS+=("${pid}")
  NAMES+=("${name}")
  log "${name} PID=${pid}, log=${log_file}"

  wait_for_port "${name}" "${pid}" "${port}" "${log_file}"
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --build)
        FORCE_BUILD=true
        shift
        ;;
      --skip-build)
        SKIP_BUILD=true
        shift
        ;;
      --skip-deps)
        SKIP_DEPS=true
        shift
        ;;
      --frontend-mode)
        [[ $# -ge 2 ]] || fail "Missing value for --frontend-mode"
        FRONTEND_MODE="$2"
        shift 2
        ;;
      --frontend-mode=*)
        FRONTEND_MODE="${1#*=}"
        shift
        ;;
      --without-segmentation)
        START_SEGMENTATION=false
        shift
        ;;
      --segmentation-backend)
        [[ $# -ge 2 ]] || fail "Missing value for --segmentation-backend"
        SEGMENTATION_BACKEND="$2"
        shift 2
        ;;
      --segmentation-backend=*)
        SEGMENTATION_BACKEND="${1#*=}"
        shift
        ;;
      --segmentation-python)
        [[ $# -ge 2 ]] || fail "Missing value for --segmentation-python"
        SEGMENTATION_PYTHON_BIN="$2"
        shift 2
        ;;
      --segmentation-python=*)
        SEGMENTATION_PYTHON_BIN="${1#*=}"
        shift
        ;;
      --env-file)
        [[ $# -ge 2 ]] || fail "Missing value for --env-file"
        ENV_FILE="$2"
        shift 2
        ;;
      --env-file=*)
        ENV_FILE="${1#*=}"
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        fail "Unknown argument: $1"
        ;;
    esac
  done

  if [[ "${FRONTEND_MODE}" != "preview" && "${FRONTEND_MODE}" != "dev" ]]; then
    fail "--frontend-mode must be either 'preview' or 'dev'"
  fi
  if [[ "${SEGMENTATION_BACKEND}" != "mock" && "${SEGMENTATION_BACKEND}" != "torch_unet" ]]; then
    fail "--segmentation-backend must be either 'mock' or 'torch_unet'"
  fi
  if [[ "${FORCE_BUILD}" == "true" && "${SKIP_BUILD}" == "true" ]]; then
    fail "--build and --skip-build cannot be combined"
  fi
}

load_env_file() {
  if [[ ! -f "${ENV_FILE}" ]]; then
    warn "Environment file not found: ${ENV_FILE}"
    warn "Copy .env.example to .env.local and fill in real values."
    return 0
  fi
  log "Loading environment from ${ENV_FILE}..."
  set -a
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
  set +a
}

validate_environment() {
  local required=(
    JWT_SECRET
    AUTH_DATABASE_URL AUTH_DATABASE_USER AUTH_DATABASE_PASSWORD
    PATIENT_DATABASE_URL PATIENT_DATABASE_USER PATIENT_DATABASE_PASSWORD
    METRIC_DATABASE_URL METRIC_DATABASE_USER METRIC_DATABASE_PASSWORD
  )
  local missing=()
  local placeholder=()
  local name value

  for name in "${required[@]}"; do
    value="${!name:-}"
    if [[ -z "${value}" ]]; then
      missing+=("${name}")
    elif [[ "${value}" == *CHANGE_ME* ]]; then
      placeholder+=("${name}")
    fi
  done

  if [[ "${#missing[@]}" -gt 0 ]]; then
    fail "Missing required environment variables: ${missing[*]}. See .env.example."
  fi
  if [[ "${#placeholder[@]}" -gt 0 ]]; then
    fail "Environment variables still use placeholders: ${placeholder[*]}."
  fi

  if [[ "${JWT_SECRET}" == "med-collab-jwt-secret-change-in-production-min-256-bits!!" ]]; then
    warn "JWT_SECRET is the old public value. Rotate it with: openssl rand -base64 48"
  fi
}

database_target() {
  local url="${AUTH_DATABASE_URL:-}"
  local host_port host port

  host_port="${url#*//}"
  host_port="${host_port%%/*}"
  host="${host_port%%:*}"
  port="${host_port##*:}"
  [[ -n "${host}" ]] || host="${MYSQL_HOST:-127.0.0.1}"
  [[ "${port}" =~ ^[0-9]+$ ]] || port="${MYSQL_PORT:-3306}"
  printf '%s %s\n' "${host}" "${port}"
}

wait_for_database() {
  local target host port
  target="$(database_target)"
  host="${target%% *}"
  port="${target##* }"

  log "Waiting for database at ${host}:${port}..."
  for _ in $(seq 1 30); do
    if (echo >"/dev/tcp/${host}/${port}") >/dev/null 2>&1; then
      log "Database is reachable."
      return 0
    fi
    sleep 1
  done
  fail "Database not reachable at ${host}:${port}. Start TiDB/MySQL first."
}

build_backend() {
  log "Building backend distributions via Gradle..."
  pushd "${ROOT_DIR}" >/dev/null
  ./gradlew --parallel \
    :auth-service:installDist \
    :patient-service:installDist \
    :metric-service:installDist \
    :api-gateway:installDist \
    -x test
  popd >/dev/null
}

backend_artifacts_present() {
  local service
  for service in "${BACKEND_SERVICES[@]}"; do
    [[ -x "${ROOT_DIR}/${service}/build/install/${service}/bin/${service}" ]] || return 1
  done
  return 0
}

prepare_frontend() {
  pushd "${FRONTEND_DIR}" >/dev/null
  if [[ ! -d "node_modules" || "${FORCE_BUILD}" == "true" ]]; then
    log "Installing frontend dependencies..."
    if [[ -f "package-lock.json" ]]; then
      npm ci --no-audit --no-fund
    else
      npm install --no-audit --no-fund
    fi
  fi
  if [[ "${FRONTEND_MODE}" == "preview" ]]; then
    if [[ ! -d "dist" || "${FORCE_BUILD}" == "true" ]]; then
      log "Building frontend..."
      npm run build
    fi
  fi
  popd >/dev/null
}

resolve_segmentation_python() {
  local candidate=""

  if [[ -n "${SEGMENTATION_PYTHON_BIN}" ]]; then
    candidate="${SEGMENTATION_PYTHON_BIN}"
  elif command -v python3.11 >/dev/null 2>&1; then
    candidate="$(command -v python3.11)"
  elif command -v python3.12 >/dev/null 2>&1; then
    candidate="$(command -v python3.12)"
  elif command -v python3 >/dev/null 2>&1; then
    candidate="$(command -v python3)"
  fi

  [[ -n "${candidate}" ]] || fail "Missing Python 3.11+ for segmentation-service"

  if ! "${candidate}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
    fail "segmentation-service requires Python >= 3.11 (current: ${candidate})"
  fi
  SEGMENTATION_HOST_PYTHON="${candidate}"
}

segmentation_imports_ok() {
  local python="$1"
  "${python}" - "${SEGMENTATION_BACKEND}" <<'PY' >/dev/null 2>&1
import sys
import fastapi, numpy, PIL, uvicorn  # noqa: F401
if sys.argv[1] == "torch_unet":
    import torch  # noqa: F401
PY
}

install_segmentation_deps() {
  local extras="dev"
  if [[ "${SEGMENTATION_BACKEND}" == "torch_unet" ]]; then
    extras="dev,unet"
  fi

  log "Installing segmentation-service dependencies (.[${extras}])..."
  pushd "${SEGMENTATION_DIR}" >/dev/null
  if command -v uv >/dev/null 2>&1; then
    uv pip install \
      --python "${SEGMENTATION_VENV_DIR}/bin/python" \
      --index-url "${PYTHON_PACKAGE_INDEX}" \
      -e ".[${extras}]"
  else
    "${SEGMENTATION_VENV_DIR}/bin/pip" install \
      --index-url "${PYTHON_PACKAGE_INDEX}" \
      -e ".[${extras}]"
  fi
  popd >/dev/null
}

prepare_segmentation_service() {
  if [[ "${START_SEGMENTATION}" != "true" ]]; then
    return 0
  fi

  [[ -d "${SEGMENTATION_DIR}" ]] || fail "Cannot find segmentation-service directory"
  resolve_segmentation_python
  ensure_port_free "${SEGMENTATION_PORT}" "segmentation-service"

  SEGMENTATION_RUNTIME_PYTHON="${SEGMENTATION_VENV_DIR}/bin/python"
  if [[ ! -x "${SEGMENTATION_RUNTIME_PYTHON}" ]]; then
    log "Creating segmentation-service virtual environment at ${SEGMENTATION_VENV_DIR}..."
    "${SEGMENTATION_HOST_PYTHON}" -m venv "${SEGMENTATION_VENV_DIR}"
  fi

  if ! segmentation_imports_ok "${SEGMENTATION_RUNTIME_PYTHON}"; then
    if [[ "${SKIP_DEPS}" == "true" ]]; then
      fail "Segmentation dependencies are missing and --skip-deps was set."
    fi
    install_segmentation_deps
    segmentation_imports_ok "${SEGMENTATION_RUNTIME_PYTHON}" \
      || fail "Segmentation dependencies are still incomplete after install."
  fi

  log "Segmentation environment OK (${SEGMENTATION_RUNTIME_PYTHON})"
}

start_backend_services() {
  local i service port bin_path
  for i in "${!BACKEND_SERVICES[@]}"; do
    service="${BACKEND_SERVICES[$i]}"
    port="${BACKEND_PORTS[$i]}"
    bin_path="${ROOT_DIR}/${service}/build/install/${service}/bin/${service}"
    [[ -x "${bin_path}" ]] || fail "Missing executable for ${service}: ${bin_path}"
    ensure_port_free "${port}" "${service}"
    start_process "${service}" "${port}" "${bin_path}"
  done
}

start_segmentation_service() {
  if [[ "${START_SEGMENTATION}" != "true" ]]; then
    log "Skipping segmentation-service startup."
    return 0
  fi

  pushd "${SEGMENTATION_DIR}" >/dev/null
  start_process \
    "segmentation-service" \
    "${SEGMENTATION_PORT}" \
    env \
    SEGMENTATION_SERVICE_ENVIRONMENT="${SEGMENTATION_ENV}" \
    SEGMENTATION_SERVICE_HOST="${SEGMENTATION_HOST}" \
    SEGMENTATION_SERVICE_PORT="${SEGMENTATION_PORT}" \
    SEGMENTATION_SERVICE_INFERENCE_BACKEND="${SEGMENTATION_BACKEND}" \
    "${SEGMENTATION_RUNTIME_PYTHON}" \
    -m uvicorn app.main:app --host "${SEGMENTATION_HOST}" --port "${SEGMENTATION_PORT}" --app-dir .
  popd >/dev/null
}

start_frontend() {
  ensure_port_free "${CLIENT_PORT}" "frontend"
  pushd "${FRONTEND_DIR}" >/dev/null
  if [[ "${FRONTEND_MODE}" == "preview" ]]; then
    start_process "frontend-preview" "${CLIENT_PORT}" npm run preview -- --host 0.0.0.0 --port "${CLIENT_PORT}"
  else
    start_process "frontend-dev" "${CLIENT_PORT}" npm run dev -- --host 0.0.0.0 --port "${CLIENT_PORT}"
  fi
  popd >/dev/null
}

health_summary() {
  local i service port path status
  log "Health checks:"
  for i in "${!BACKEND_SERVICES[@]}"; do
    service="${BACKEND_SERVICES[$i]}"
    port="${BACKEND_PORTS[$i]}"
    path="${BACKEND_PATHS[$i]}"
    status="$(http_status "http://127.0.0.1:${port}${path}")"
    log "  ${service}  http://localhost:${port}${path}  -> ${status}"
  done
  if [[ "${START_SEGMENTATION}" == "true" ]]; then
    status="$(http_status "http://${SEGMENTATION_HOST}:${SEGMENTATION_PORT}/health")"
    log "  segmentation  http://localhost:${SEGMENTATION_PORT}/health  -> ${status}"
  fi
  status="$(http_status "http://127.0.0.1:${CLIENT_PORT}/")"
  log "  frontend      http://localhost:${CLIENT_PORT}  -> ${status}"
}

watch_processes() {
  log "All services are running. Press Ctrl+C to stop everything."
  log "Backend: 8081(auth), 8082(patient), 8083(metric), 8088(gateway)"
  if [[ "${START_SEGMENTATION}" == "true" ]]; then
    log "Segmentation: http://localhost:${SEGMENTATION_PORT} (backend=${SEGMENTATION_BACKEND})"
  fi
  log "Frontend: http://localhost:${CLIENT_PORT}"
  log "Logs: ${LOG_DIR}"

  while true; do
    local i
    for i in "${!PIDS[@]}"; do
      if ! kill -0 "${PIDS[$i]}" 2>/dev/null; then
        fail "${NAMES[$i]} exited unexpectedly. Check ${LOG_DIR}/${NAMES[$i]}.log"
      fi
    done
    sleep 3
  done
}

main() {
  parse_args "$@"
  trap cleanup INT TERM EXIT

  load_env_file
  validate_environment

  require_cmd java
  require_cmd node
  require_cmd npm
  [[ -x "${ROOT_DIR}/gradlew" ]] || fail "Cannot find executable gradlew in project root"
  [[ -d "${FRONTEND_DIR}" ]] || fail "Cannot find frontend directory"

  mkdir -p "${LOG_DIR}"
  wait_for_database

  if [[ "${SKIP_BUILD}" == "false" ]]; then
    if ! backend_artifacts_present || [[ "${FORCE_BUILD}" == "true" ]]; then
      build_backend
    fi
    prepare_frontend
  else
    backend_artifacts_present || fail "Backend artifacts missing and --skip-build was set."
  fi

  prepare_segmentation_service
  start_backend_services
  start_segmentation_service
  start_frontend
  health_summary
  watch_processes
}

main "$@"
