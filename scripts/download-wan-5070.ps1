# Download Wan 2.1 + 2.2 repack files into C:\AI\film-models (5070 Phase 1).
# Usage: from repo root, .\.venv\Scripts\Activate.ps1 then .\scripts\download-wan-5070.ps1

$ErrorActionPreference = "Stop"
$hf = Join-Path $PSScriptRoot ".." ".venv" "Scripts" "hf.exe" | Resolve-Path
$fm = "C:\AI\film-models"

function Install-HfFile($repo, $repoPath, $destDir, $destName) {
  $staging = Join-Path $fm "_dl\$destName"
  & $hf download $repo $repoPath --local-dir $staging
  $nested = Join-Path $staging ($repoPath -replace '/', '\')
  New-Item -ItemType Directory -Force -Path $destDir | Out-Null
  Move-Item -LiteralPath $nested -Destination (Join-Path $destDir $destName) -Force
  Write-Host "OK: $(Join-Path $destDir $destName)"
}

Install-HfFile "Comfy-Org/Wan_2.2_ComfyUI_Repackaged" `
  "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors" `
  "$fm\text_encoders" "umt5_xxl_fp8_e4m3fn_scaled.safetensors"

Install-HfFile "Comfy-Org/Wan_2.2_ComfyUI_Repackaged" `
  "split_files/diffusion_models/wan2.2_ti2v_5B_fp16.safetensors" `
  "$fm\diffusion_models" "wan2.2_ti2v_5B_fp16.safetensors"
Install-HfFile "Comfy-Org/Wan_2.2_ComfyUI_Repackaged" `
  "split_files/vae/wan2.2_vae.safetensors" `
  "$fm\vae" "wan2.2_vae.safetensors"

Install-HfFile "Comfy-Org/Wan_2.1_ComfyUI_repackaged" `
  "split_files/diffusion_models/wan2.1_t2v_1.3B_fp16.safetensors" `
  "$fm\diffusion_models" "wan2.1_t2v_1.3B_fp16.safetensors"
Install-HfFile "Comfy-Org/Wan_2.1_ComfyUI_repackaged" `
  "split_files/vae/wan_2.1_vae.safetensors" `
  "$fm\vae" "wan_2.1_vae.safetensors"

Write-Host "Done. Remove staging: Remove-Item -Recurse -Force $fm\_dl"
