#!/usr/bin/env bash
# Copy local coursework artifacts outside the repository and write a checksum manifest.
#
# Usage: scripts/backup-coursework-artifacts.sh <target-dir> [--with-busbra]
#
# Refuses to write into an existing directory: merging two backups silently would
# make the checksum manifest describe neither source.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${1:-}"
INCLUDE_BUSBRA="false"

if [[ -z "${TARGET}" ]]; then
  echo "usage: $0 <target-dir> [--with-busbra]" >&2
  exit 2
fi
shift
for arg in "$@"; do
  case "${arg}" in
    --with-busbra) INCLUDE_BUSBRA="true" ;;
    *) echo "unknown option: ${arg}" >&2; exit 2 ;;
  esac
done

if [[ -e "${TARGET}" ]]; then
  echo "refusing to overwrite existing path: ${TARGET}" >&2
  exit 1
fi

SOURCES=(
  "segmentation-service/var/coursework"
  ".data/moe-unet"
)
if [[ "${INCLUDE_BUSBRA}" == "true" ]]; then
  SOURCES+=("BUSBRA")
fi

mkdir -p "${TARGET}"
COUNT_FILE="${TARGET}/FILE-COUNTS.txt"
: > "${COUNT_FILE}"

for source in "${SOURCES[@]}"; do
  if [[ ! -d "${REPO_ROOT}/${source}" ]]; then
    echo "skip missing source: ${source}"
    continue
  fi
  destination="${TARGET}/${source}"
  mkdir -p "${destination}"
  # Preserve permissions and symlinks as-is; the checksum manifest records content.
  cp -a "${REPO_ROOT}/${source}/." "${destination}/"
  files=$(find "${destination}" -type f | wc -l | tr -d ' ')
  printf '%s\t%s\n' "${files}" "${source}" >> "${COUNT_FILE}"
  echo "copied ${files} files from ${source}"
done

cd "${TARGET}"
find . -type f ! -name SHA256SUMS ! -name FILE-COUNTS.txt -print0 \
  | sort -z \
  | xargs -0 shasum -a 256 > SHA256SUMS

echo "wrote ${TARGET}/SHA256SUMS"
echo "verify with: (cd ${TARGET} && shasum -a 256 -c SHA256SUMS | tail -5)"
