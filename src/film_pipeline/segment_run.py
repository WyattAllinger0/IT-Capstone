from __future__ import annotations

import json
import math
import subprocess
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Literal

import httpx

from film_pipeline import comfy_client
from film_pipeline.comfy_pool import (
    admission_gate_for_profile,
    comparison_worker_count,
    estimate_job_gb,
    resolve_comfy_url,
    url_lock,
)
from film_pipeline.comfy_client import (
    _inject_tail_media,
    load_workflow_path,
    resolve_comfy_output_path,
)
from film_pipeline.profiles import (
    candidate_report_tier,
    profile_document,
    resolve_chain_tail_frame_count,
    workflow_path_for_candidate,
)
from film_pipeline.segment_workflow import (
    chain_conditioning_label,
    chain_i2v_workflow_path_for_profile,
)
from film_pipeline.segment_tail import (
    TailExtractError,
    extract_last_frame_png,
    extract_tail_clip,
)
from film_pipeline.settings import repo_root

ExecutionMode = Literal["chain", "concurrent"]
SEGMENT_PROMPT_SET_ID = "segment_run"


def _projects_root() -> Path:
    return repo_root() / "data" / "film-projects"


def _segment_count(target_duration_s: float, segment_duration_s: float) -> int:
    if segment_duration_s <= 0:
        raise ValueError("segment_duration_s must be positive")
    return max(1, int(math.ceil(target_duration_s / segment_duration_s)))


def build_segment_prompts(
    base_prompt: str,
    *,
    segment_count: int,
    extra_prompts: list[str] | None = None,
) -> list[dict[str, Any]]:
    if extra_prompts:
        if len(extra_prompts) != segment_count:
            raise ValueError(
                f"extra_prompts length {len(extra_prompts)} must match segment_count {segment_count}"
            )
        texts = extra_prompts
    else:
        texts = [
            f"{base_prompt.strip()} — segment {i + 1}/{segment_count}"
            for i in range(segment_count)
        ]
    return [{"id": f"seg_{i}", "text": t, "index": i} for i, t in enumerate(texts)]


def _write_manifest(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _resolve_output_mp4(history_output: str | None, basename: str) -> Path | None:
    if not history_output:
        return None
    # Comfy output path is relative to Comfy output dir; store manifest path as reported.
    return Path(history_output)


def stitch_segments(segment_paths: list[Path], master_path: Path) -> None:
    if not segment_paths:
        raise ValueError("No segments to stitch")
    master_path.parent.mkdir(parents=True, exist_ok=True)
    list_file = master_path.parent / "concat_list.txt"
    lines = [f"file '{p.resolve()}'" for p in segment_paths if p.is_file()]
    if not lines:
        raise FileNotFoundError("No segment files on disk for stitch")
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(master_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg concat failed: {result.stderr or result.stdout}")


def run_segment_batch(
    *,
    profile: str,
    candidate_id: str,
    execution_mode: ExecutionMode,
    base_prompt: str,
    segment_duration_s: float = 4.0,
    target_duration_s: float = 60.0,
    segment_prompts: list[str] | None = None,
    project_id: str | None = None,
    comparison_job_id: str | None = None,
    seed: int | None = 101,
    stitch: bool = True,
) -> dict[str, Any]:
    if not comfy_client.ping(
        resolve_comfy_url(profile, candidate_id, strategy="least_busy")
    ):
        from film_pipeline.comparison import ComfyUnavailableError

        raise ComfyUnavailableError("ComfyUI is not reachable for segment run")

    pid = project_id or str(uuid.uuid4())
    project_dir = _projects_root() / pid
    segments_dir = project_dir / "segments"
    segments_dir.mkdir(parents=True, exist_ok=True)

    count = _segment_count(target_duration_s, segment_duration_s)
    prompts = build_segment_prompts(
        base_prompt,
        segment_count=count,
        extra_prompts=segment_prompts,
    )
    tail_frames = resolve_chain_tail_frame_count(profile)
    tier_label = candidate_report_tier(candidate_id)
    t2v_path = workflow_path_for_candidate(candidate_id)
    i2v_path = chain_i2v_workflow_path_for_profile(profile)
    root = repo_root()
    try:
        rel_i2v = str(i2v_path.relative_to(root))
    except ValueError:
        rel_i2v = str(i2v_path)

    manifest: dict[str, Any] = {
        "project_id": pid,
        "profile": profile,
        "candidate_id": candidate_id,
        "execution_mode": execution_mode,
        "segment_count": count,
        "segment_duration_s": segment_duration_s,
        "target_duration_s": target_duration_s,
        "chain_tail_frame_count": tail_frames,
        "chain_i2v_workflow": rel_i2v,
        "segments": [],
    }
    manifest_path = project_dir / "manifest.json"

    gate = admission_gate_for_profile(profile)
    url_strategy: str = "least_busy" if execution_mode == "concurrent" else "fixed"
    workers = 1 if execution_mode == "chain" else comparison_worker_count(profile)
    progress_lock = threading.Lock()
    segment_results: list[dict[str, Any]] = [{} for _ in range(count)]

    def _run_index(index: int, prompt_entry: dict[str, Any]) -> dict[str, Any]:
        seg_dir = segments_dir / f"{index:03d}"
        seg_dir.mkdir(parents=True, exist_ok=True)
        basename = f"seg_{index:03d}"
        comfy_url = resolve_comfy_url(profile, candidate_id, strategy=url_strategy)  # type: ignore[arg-type]
        estimate = estimate_job_gb(profile, candidate_id)
        token: str | None = None

        if execution_mode == "chain" and index > 0:
            prev = segment_results[index - 1]
            prev_path_str = prev.get("output_path")
            if not prev.get("ok") or not prev_path_str:
                raise RuntimeError(f"Segment {index - 1} did not complete; cannot chain")
            prev_path = resolve_comfy_output_path(str(prev_path_str))
            if prev_path is None:
                raise RuntimeError(
                    f"Cannot resolve prior segment output on disk: {prev_path_str!r} "
                    "(set COMFY_OUTPUT_DIR in .env)"
                )
            tail_video = seg_dir / "tail_24f.mp4"
            tail_png = seg_dir / "tail_last.png"
            try:
                extract_tail_clip(
                    prev_path,
                    tail_video,
                    tail_frame_count=tail_frames,
                )
                media_path = str(tail_video.resolve())
                prefer_video = True
                tail_ok = True
            except TailExtractError:
                extract_last_frame_png(prev_path, tail_png)
                media_path = str(tail_png.resolve())
                prefer_video = False
                tail_ok = False
            cc = chain_conditioning_label(
                i2v_path, prefer_video=prefer_video, tail_ok=tail_ok
            )
            chain_meta = {"chain_conditioning": cc}

            workflow = load_workflow_path(i2v_path)
            workflow = _inject_tail_media(workflow, media_path, prefer_video=prefer_video)
        else:
            workflow = load_workflow_path(t2v_path)
            chain_meta = {}

        if gate is not None:
            token = gate.acquire(estimate)
        try:
            with url_lock(comfy_url):
                result = comfy_client.generate_for_candidate_with_workflow(
                    candidate_id,
                    workflow,
                    prompt_entry["text"],
                    seed=seed + index if seed is not None else None,
                    host_profile=profile,
                    tier=tier_label,
                    prompt_set_id=SEGMENT_PROMPT_SET_ID,
                    prompt_id=prompt_entry["id"],
                    comparison_job_id=comparison_job_id,
                    output_basename=basename,
                    comfy_url=comfy_url,
                    emit_extra={
                        "segment_index": index,
                        "segment_project_id": pid,
                        "execution_mode": execution_mode,
                        **chain_meta,
                    },
                )
        finally:
            if gate is not None and token is not None:
                gate.release(token)

        rel_out = result.get("output_path")
        resolved = resolve_comfy_output_path(str(rel_out) if rel_out else None)
        return {
            "ok": True,
            "index": index,
            "prompt_id": prompt_entry["id"],
            "output_path": str(resolved) if resolved else rel_out,
            "output_path_comfy": rel_out,
            "wall_seconds": result.get("wall_seconds"),
            "comfyui_url": result.get("comfyui_url"),
            **chain_meta,
        }

    def _run_index_safe(index: int, prompt_entry: dict[str, Any]) -> dict[str, Any]:
        try:
            return _run_index(index, prompt_entry)
        except (
            FileNotFoundError,
            TimeoutError,
            httpx.HTTPError,
            json.JSONDecodeError,
            RuntimeError,
            TailExtractError,
        ) as exc:
            return {
                "ok": False,
                "index": index,
                "prompt_id": prompt_entry["id"],
                "error": str(exc),
            }

    if execution_mode == "chain":
        for i, entry in enumerate(prompts):
            segment_results[i] = _run_index_safe(i, entry)
            manifest["segments"] = list(segment_results)
            _write_manifest(manifest_path, manifest)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(_run_index_safe, i, entry): i for i, entry in enumerate(prompts)
            }
            for fut in as_completed(futures):
                idx = futures[fut]
                segment_results[idx] = fut.result()
                with progress_lock:
                    manifest["segments"] = list(segment_results)
                    _write_manifest(manifest_path, manifest)

    ok_count = sum(1 for s in segment_results if s.get("ok"))
    master_path = project_dir / "master.mp4"
    stitched = False
    if stitch and ok_count == count:
        paths: list[Path] = []
        for s in segment_results:
            raw = s.get("output_path")
            if not raw:
                continue
            p = Path(str(raw))
            if not p.is_file():
                resolved = resolve_comfy_output_path(str(raw))
                if resolved is not None:
                    p = resolved
            paths.append(p)
        try:
            stitch_segments(paths, master_path)
            stitched = True
        except (OSError, RuntimeError, FileNotFoundError, ValueError):
            stitched = False

    manifest["segments"] = segment_results
    manifest["stitched"] = stitched
    manifest["master_path"] = str(master_path) if stitched else None
    _write_manifest(manifest_path, manifest)

    return {
        "project_id": pid,
        "manifest_path": str(manifest_path),
        "execution_mode": execution_mode,
        "segment_count": count,
        "totals": {"attempted": count, "ok": ok_count, "failed": count - ok_count},
        "stitched": stitched,
        "master_path": str(master_path) if stitched else None,
        "segments": segment_results,
    }


def comfy_pool_health(profile: str) -> list[dict[str, Any]]:
    from film_pipeline.comfy_client import fetch_queue_status, fetch_system_stats

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    doc = profile_document(profile)
    for block in doc.get("comfy_instances") or []:
        url = str(block.get("url") or "").strip().rstrip("/")
        if not url or url in seen:
            continue
        seen.add(url)
        row: dict[str, Any] = {
            "url": url,
            "candidates": list(block.get("candidates") or []),
            "reachable": comfy_client.ping(url),
        }
        if row["reachable"]:
            try:
                row["system_stats"] = fetch_system_stats(url)
                queue = fetch_queue_status(url)
                row["queue_pending"] = len(queue.get("queue_pending") or [])
                row["queue_running"] = len(queue.get("queue_running") or [])
            except httpx.HTTPError as exc:
                row["error"] = str(exc)
        out.append(row)
    if not out:
        from film_pipeline.settings import get_settings

        default = get_settings().comfyui_url.rstrip("/")
        out.append({"url": default, "candidates": [], "reachable": comfy_client.ping(default)})
    return out
