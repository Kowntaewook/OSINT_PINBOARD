#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
model_dir="$repo_root/data/model_cache"
python="$repo_root/.venv/bin/python"
hub="$model_dir/plonk-hf/hub"

for required in "$python" "$model_dir/plonk-hf" "$model_dir/plonk-target" \
                "$model_dir/megaloc/megaloc_model.py" \
                "$model_dir/megaloc/model.safetensors"; do
  if [[ ! -e "$required" ]]; then
    printf 'Missing local model dependency: %s\n' "$required" >&2
    exit 1
  fi
done

# Reuse models already present in the existing Hugging Face cache. HF_HOME is
# set to the local PLONK cache below, so GeoCLIP and Florence need to be visible
# there as well.
source_hf_hub="${HF_HOME:-$HOME/.cache/huggingface}/hub"
for model_repo in models--openai--clip-vit-large-patch14 \
                  models--florence-community--Florence-2-base-ft; do
  if [[ ! -e "$hub/$model_repo" && -d "$source_hf_hub/$model_repo" ]]; then
    ln -s "$source_hf_hub/$model_repo" "$hub/$model_repo"
  fi
done

for model_repo in models--openai--clip-vit-large-patch14 \
                  models--florence-community--Florence-2-base-ft; do
  if ! compgen -G "$hub/$model_repo/snapshots/*/model.safetensors" > /dev/null; then
    printf 'Missing cached model weights: %s\n' "$model_repo" >&2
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
