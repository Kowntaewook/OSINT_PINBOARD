#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
model_dir="$repo_root/data/model_cache"
python="$repo_root/.venv/bin/python"

for required in "$python" "$model_dir/plonk-hf" "$model_dir/plonk-target" \
                "$model_dir/megaloc/megaloc_model.py" \
                "$model_dir/megaloc/model.safetensors"; do
  if [[ ! -e "$required" ]]; then
    printf 'Missing local model dependency: %s\n' "$required" >&2
    exit 1
  fi
done

export OSINT_PINBOARD_DATA="$repo_root/data/live"
export HF_HOME="$model_dir/plonk-hf"
export HF_HUB_OFFLINE=1
export MPLCONFIGDIR="$model_dir/mpl"
export PYTHONPATH="$repo_root:$model_dir/plonk-target${PYTHONPATH:+:$PYTHONPATH}"
export OSINT_PINBOARD_MEGALOC_REPO="$model_dir/megaloc"
export OSINT_PINBOARD_MEGALOC_WEIGHTS="$model_dir/megaloc/model.safetensors"

exec "$python" -m osint_pinboard.cli serve --port "${1:-8788}"
