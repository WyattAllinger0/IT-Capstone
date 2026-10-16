#!/usr/bin/env bash
# DGX Spark Phase 1 — Wan 14B, Hunyuan T2V, LTX 2.3 weights via Hugging Face.
# Run from repo root after: hf auth login
#
#   cd ~/IT-Capstone
#   source .venv/bin/activate
#   pip install -U huggingface_hub
#   bash scripts/download-spark-models.sh
#
# Long run: tmux new -s models && bash scripts/download-spark-models.sh 2>&1 | tee ~/model-download.log

set -euo pipefail

FM=/opt/ai/film-models
CM=/opt/ai/ComfyUI/models
REPO_ROOT="${REPO_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"

mkdir -p "$FM"/{diffusion_models,text_encoders,vae,output/video}
mkdir -p "$CM"/{checkpoints,text_encoders,loras,latent_upscale_models}

cd "$REPO_ROOT"
if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
# shellcheck source=/dev/null
source .venv/bin/activate
pip install -U pip huggingface_hub

hf_get() {
  local repo="$1" relpath="$2" destdir="$3"
  local fname found staging
  fname=$(basename "$relpath")
  if [[ -f "$destdir/$fname" ]]; then
    echo "SKIP (exists): $destdir/$fname"
    return 0
  fi
  mkdir -p "$destdir"
  staging=$(mktemp -d)
  echo "========== $repo :: $relpath =========="
  hf download "$repo" "$relpath" --local-dir "$staging"
  found=$(find "$staging" -type f -name "$fname" | head -1)
  if [[ -z "$found" ]]; then
    echo "ERROR: $fname not found under $staging"
    find "$staging" | head -20
    exit 1
  fi
  mv -f "$found" "$destdir/$fname"
  rm -rf "$staging"
  echo "OK -> $destdir/$fname"
}

echo "film-models: $FM"
echo "LTX under Comfy: $CM"
echo ""

WAN=Comfy-Org/Wan_2.2_ComfyUI_Repackaged
hf_get "$WAN" split_files/diffusion_models/wan2.2_t2v_high_noise_14B_fp8_scaled.safetensors "$FM/diffusion_models"
hf_get "$WAN" split_files/diffusion_models/wan2.2_t2v_low_noise_14B_fp8_scaled.safetensors "$FM/diffusion_models"
hf_get "$WAN" split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors "$FM/text_encoders"
hf_get "$WAN" split_files/vae/wan2.2_vae.safetensors "$FM/vae"

HY=Comfy-Org/HunyuanVideo_repackaged
hf_get "$HY" split_files/diffusion_models/hunyuan_video_t2v_720p_bf16.safetensors "$FM/diffusion_models"
hf_get "$HY" split_files/text_encoders/clip_l.safetensors "$FM/text_encoders"
hf_get "$HY" split_files/text_encoders/llava_llama3_fp8_scaled.safetensors "$FM/text_encoders"
hf_get "$HY" split_files/vae/hunyuan_video_vae_bf16.safetensors "$FM/vae"

hf_get Lightricks/LTX-2.3-fp8 ltx-2.3-22b-dev-fp8.safetensors "$CM/checkpoints"
hf_get Lightricks/LTX-2.3 ltx-2.3-spatial-upscaler-x2-1.1.safetensors "$CM/latent_upscale_models"
hf_get Comfy-Org/ltx-2 split_files/text_encoders/gemma_3_12B_it_fp4_mixed.safetensors "$CM/text_encoders"
hf_get Comfy-Org/ltx-2.3 split_files/loras/ltx_2.3_22b_distilled_1.1_lora_dynamic_fro09_avg_rank_111_bf16.safetensors "$CM/loras"

echo ""
echo "========== DONE =========="
ls -lh "$FM/diffusion_models" "$FM/text_encoders" "$FM/vae"
ls -lh "$CM/checkpoints" "$CM/text_encoders" "$CM/loras" "$CM/latent_upscale_models"
