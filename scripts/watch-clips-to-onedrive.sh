#!/bin/bash
# Copy finished Comfy MP4s into Mizzou OneDrive for team sync (leave source in place for segment chain).
# Watch: /opt/ai/ComfyUI/output (includes output/video/ from Workbench prefix).
# Dest:  ~/OneDrive/IT Capstone/team-output/video
# Subfolders under output/video (burst runs write one folder per prompt) are mirrored into DEST.
#
#   sudo apt install -y inotify-tools
#   bash scripts/watch-clips-to-onedrive.sh
#   # or: tmux new -s onedrive-mv

set -eu

STAGING_ROOT="/opt/ai/ComfyUI/output"
DEST="${HOME}/OneDrive/IT Capstone/team-output/video"

if ! command -v inotifywait >/dev/null 2>&1; then
  echo "Install inotify-tools: sudo apt install -y inotify-tools" >&2
  exit 1
fi

mkdir -p "${STAGING_ROOT}/video" "${DEST}"

echo "Watching: ${STAGING_ROOT}"
echo "Destination: ${DEST}"
echo "Press Ctrl+C to stop."

inotifywait -m -r -e close_write -e moved_to --format '%w%f' "${STAGING_ROOT}" | while IFS= read -r filepath; do
  case "${filepath}" in
    *.mp4|*.MP4) ;;
    *) continue ;;
  esac
  if [ ! -f "${filepath}" ]; then
    continue
  fi
  # Mirror the path under STAGING_ROOT so burst per-prompt folders stay separated.
  rel="${filepath#${STAGING_ROOT}/}"
  reldir=$(dirname "${rel}")
  case "${reldir}" in
    .|video) subdir="" ;;
    video/*) subdir="${reldir#video/}" ;;
    *) subdir="${reldir}" ;;
  esac
  if [ -n "${subdir}" ]; then
    target_dir="${DEST}/${subdir}"
  else
    target_dir="${DEST}"
  fi
  mkdir -p "${target_dir}"
  echo "Copying ${rel} -> OneDrive..."
  cp -f "${filepath}" "${target_dir}/$(basename "${rel}")"
done
