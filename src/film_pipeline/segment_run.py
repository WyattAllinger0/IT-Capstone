from __future__ import annotations

import json
import math
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import httpx

from film_pipeline import comfy_client
from film_pipeline.comfy_pool import (
    abort_comfy_url_assignment,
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
    resolve_chain_tail_discard_frames,
    resolve_chain_tail_frame_count,
    workflow_path_for_candidate,
)
from film_pipeline.segment_workflow import (
    chain_conditioning_label,
    chain_i2v_workflow_path_for_profile,
)
from film_pipeline.segment_tail import (
    TailExtractError,
    discard_trailing_frames,
    extract_last_frame_png,
    extract_tail_clip,
)
from film_pipeline.segment_manifest import (
    archive_segment_outputs,
    continuity_warnings,
    seed_segment_results,
    validate_project_id_slug,
    validate_resume_params,
)
from film_pipeline.settings import repo_root
from film_pipeline.video_merge import concat_videos

ExecutionMode = Literal["chain", "concurrent"]
SEGMENT_PROMPT_SET_ID = "segment_run"


def _projects_root() -> Path:
    from film_pipeline.segment_manifest import projects_root

    return projects_root()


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


class ComfySegmentError(RuntimeError):
    """A segment Comfy ran (or refused) but that did not produce a usable video."""

    def __init__(
        self,
        message: str,
        *,
        comfy_prompt_id: str | None = None,
        comfy_status: str | None = None,
        comfy_error: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.comfy_prompt_id = comfy_prompt_id
        self.comfy_status = comfy_status
        self.comfy_error = comfy_error


def _write_comfy_history(path: Path, comfy_prompt_id: str | None, history: dict[str, Any]) -> None:
    """Save the slice of Comfy's history entry worth reading later (no graph, no binaries)."""
    outputs: dict[str, Any] = {}
    for node_id, node_out in (history.get("outputs") or {}).items():
        if not isinstance(node_out, dict):
            continue
        slim: dict[str, Any] = {}
        for kind in ("gifs", "videos", "images"):
            items = node_out.get(kind)
            if isinstance(items, list):
                slim[kind] = [
                    {k: item.get(k) for k in ("filename", "subfolder", "type") if k in item}
                    for item in items
                    if isinstance(item, dict)
                ]
        if slim:
            outputs[str(node_id)] = slim
    payload = {
        "comfy_prompt_id": comfy_prompt_id,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "status": history.get("status"),
        "outputs": outputs,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _resolve_output_mp4(history_output: str | None, basename: str) -> Path | None:
    if not history_output:
        return None
    # Comfy output path is relative to Comfy output dir; store manifest path as reported.
    return Path(history_output)


def collect_segment_stitch_paths(
    segment_results: list[dict[str, Any]],
) -> tuple[list[Path], list[str]]:
    """Resolve stitch inputs. A row with no output_path is reported, not raised."""
    paths: list[Path] = []
    missing: list[str] = []
    for s in segment_results:
        raw = s.get("output_path")
        if raw is None:
            missing.append(f"segment {s.get('index')} missing output_path")
            continue
        direct = Path(str(raw))
        if direct.is_file():
            paths.append(direct)
            continue
        resolved = resolve_comfy_output_path(str(raw))
        if resolved is not None and resolved.is_file():
            paths.append(resolved)
            continue
        missing.append(str(raw))
    return paths, missing


def stitch_segments(segment_paths: list[Path], master_path: Path) -> None:
    concat_videos(segment_paths, master_path)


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
    start_segment_index: int = 0,
    end_segment_index: int | None = None,
    preserve_after_end: bool = True,
    display_name: str | None = None,
) -> dict[str, Any]:
    from film_pipeline.comfy_pool import comfy_preflight_ok

    if not comfy_preflight_ok(profile, [candidate_id]):
        from film_pipeline.comparison import ComfyUnavailableError

        raise ComfyUnavailableError("ComfyUI is not reachable for segment run")

    count = _segment_count(target_duration_s, segment_duration_s)
    end_idx = count - 1 if end_segment_index is None else end_segment_index

    if project_id:
        validate_project_id_slug(project_id)
        pid = project_id
    else:
        pid = str(uuid.uuid4())

    project_dir = _projects_root() / pid
    manifest_file = project_dir / "manifest.json"
    existing_manifest: dict[str, Any] | None = None
    if manifest_file.is_file():
        existing_manifest = json.loads(manifest_file.read_text(encoding="utf-8"))

    validate_resume_params(
        execution_mode=execution_mode,
        start_segment_index=start_segment_index,
        end_segment_index=end_idx,
        segment_count=count,
        preserve_after_end=preserve_after_end,
        existing_manifest=existing_manifest,
        profile=profile,
        candidate_id=candidate_id,
    )

    segments_dir = project_dir / "segments"
    segments_dir.mkdir(parents=True, exist_ok=True)

    prompts = build_segment_prompts(
        base_prompt,
        segment_count=count,
        extra_prompts=segment_prompts,
    )
    tail_frames = resolve_chain_tail_frame_count(profile)
    discard_frames = (
        resolve_chain_tail_discard_frames(profile) if execution_mode == "chain" else 0
    )
    tier_label = candidate_report_tier(candidate_id)
    t2v_path = workflow_path_for_candidate(candidate_id)
    i2v_path = chain_i2v_workflow_path_for_profile(profile)
    root = repo_root()
    try:
        rel_i2v = str(i2v_path.relative_to(root))
    except ValueError:
        rel_i2v = str(i2v_path)

    if existing_manifest:
        manifest = dict(existing_manifest)
        manifest.update(
            {
                "profile": profile,
                "candidate_id": candidate_id,
                "execution_mode": execution_mode,
                "segment_count": count,
                "segment_duration_s": segment_duration_s,
                "target_duration_s": target_duration_s,
                "chain_tail_frame_count": tail_frames,
                "chain_tail_discard_frames": discard_frames,
                "chain_i2v_workflow": rel_i2v,
            }
        )
    else:
        manifest = {
            "project_id": pid,
            "display_name": (display_name or "").strip() or None,
            "profile": profile,
            "candidate_id": candidate_id,
            "execution_mode": execution_mode,
            "segment_count": count,
            "segment_duration_s": segment_duration_s,
            "target_duration_s": target_duration_s,
            "chain_tail_frame_count": tail_frames,
            "chain_tail_discard_frames": discard_frames,
            "chain_i2v_workflow": rel_i2v,
            "segments": [],
            "runs": [],
        }
    if display_name and not existing_manifest:
        manifest["display_name"] = display_name.strip()

    manifest["base_prompt"] = base_prompt
    manifest["segment_prompts"] = segment_prompts or [
        p["text"] for p in prompts
    ]

    gate = admission_gate_for_profile(profile)
    url_strategy: str = "least_busy" if execution_mode == "concurrent" else "fixed"
    workers = 1 if execution_mode == "chain" else comparison_worker_count(profile)
    progress_lock = threading.Lock()
    segment_results: list[dict[str, Any]] = [{} for _ in range(count)]
    if existing_manifest:
        segment_results = seed_segment_results(existing_manifest, count)

    run_indices = list(range(start_segment_index, end_idx + 1))

    def _segment_already_trimmed(row: dict[str, Any]) -> bool:
        path = str(row.get("output_path") or "")
        if Path(path).name.endswith("_trimmed.mp4"):
            return True
        recorded = row.get("chain_tail_discard_frames")
        try:
            return recorded is not None and int(recorded) == discard_frames
        except (TypeError, ValueError):
            return False

    def _trim_kept_segment(row: dict[str, Any]) -> dict[str, Any]:
        """Drop the color tail from a clip this run did not just generate."""
        if discard_frames <= 0 or not row.get("ok") or not row.get("output_path"):
            return row
        if _segment_already_trimmed(row):
            return row
        raw = resolve_comfy_output_path(str(row["output_path"]))
        if raw is None:
            raise TailExtractError(
                f"Cannot resolve stored segment output on disk: {row.get('output_path')!r}"
            )
        index = int(row.get("index") if row.get("index") is not None else -1)
        kept_dir = segments_dir / f"{index:03d}"
        kept_dir.mkdir(parents=True, exist_ok=True)
        trimmed = kept_dir / f"seg_{index:03d}_trimmed.mp4"
        deliver = discard_trailing_frames(raw, trimmed, discard_frames=discard_frames)
        updated = dict(row)
        updated["output_path_raw"] = str(raw)
        updated["output_path"] = str(deliver)
        updated["chain_tail_discard_frames"] = discard_frames
        return updated

    def _run_index(index: int, prompt_entry: dict[str, Any]) -> dict[str, Any]:
        seg_dir = segments_dir / f"{index:03d}"
        seg_dir.mkdir(parents=True, exist_ok=True)
        basename = f"seg_{index:03d}"
        estimate = estimate_job_gb(profile, candidate_id)
        token: str | None = None
        comfy_url: str | None = None

        if execution_mode == "chain" and index > 0:
            prev = segment_results[index - 1]
            if discard_frames > 0:
                prev = _trim_kept_segment(prev)
                segment_results[index - 1] = prev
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
            comfy_url = resolve_comfy_url(profile, candidate_id, strategy=url_strategy)  # type: ignore[arg-type]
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
        except (
            FileNotFoundError,
            TimeoutError,
            httpx.HTTPError,
            json.JSONDecodeError,
            RuntimeError,
            OSError,
            ValueError,
        ):
            if comfy_url:
                abort_comfy_url_assignment(comfy_url)
            raise
        finally:
            if gate is not None and token is not None:
                gate.release(token)

        comfy_prompt_id = result.get("prompt_id")
        history = result.get("history") or {}
        _write_comfy_history(seg_dir / "comfy_history.json", comfy_prompt_id, history)

        failure = comfy_client.history_failure(history)
        if failure is not None:
            detail = failure.get("exception_message") or failure
            raise ComfySegmentError(
                f"ComfyUI reported an error: {detail}",
                comfy_prompt_id=comfy_prompt_id,
                comfy_status="error",
                comfy_error=failure,
            )

        rel_out = result.get("output_path")
        resolved = resolve_comfy_output_path(str(rel_out) if rel_out else None)
        if resolved is None:
            raise ComfySegmentError(
                f"ComfyUI finished without a video file on disk (history output: {rel_out!r})",
                comfy_prompt_id=comfy_prompt_id,
                comfy_status="success",
                comfy_error={"reason": "no_output_on_disk", "output_path_comfy": rel_out},
            )
        deliver_path = resolved
        if execution_mode == "chain" and discard_frames > 0:
            trimmed = seg_dir / f"{basename}_trimmed.mp4"
            deliver_path = discard_trailing_frames(
                resolved,
                trimmed,
                discard_frames=discard_frames,
            )
        return {
            "ok": True,
            "index": index,
            "prompt_id": prompt_entry["id"],
            "comfy_prompt_id": comfy_prompt_id,
            "comfy_status": "success",
            "comfy_error": None,
            "output_path": str(deliver_path),
            "output_path_comfy": rel_out,
            "output_path_raw": str(resolved) if deliver_path != resolved else None,
            "chain_tail_discard_frames": discard_frames if execution_mode == "chain" else 0,
            "wall_seconds": result.get("wall_seconds"),
            "comfyui_url": result.get("comfyui_url"),
            "generation_event_id": result.get("event_id"),
            "prompt_text": prompt_entry["text"],
            **chain_meta,
        }

    def _run_index_safe(index: int, prompt_entry: dict[str, Any]) -> dict[str, Any]:
        seg_dir = segments_dir / f"{index:03d}"
        prior: dict[str, Any] | None = None
        if segment_results[index].get("ok"):
            prior = dict(segment_results[index])
            archive_segment_outputs(seg_dir)
        failed: dict[str, Any] = {
            "ok": False,
            "index": index,
            "prompt_id": prompt_entry["id"],
            "prompt_text": prompt_entry["text"],
        }

        def _failure(exc: BaseException, row: dict[str, Any]) -> dict[str, Any]:
            if prior is not None:
                kept = dict(prior)
                kept["retry_failed"] = True
                kept["retry_error"] = str(exc)
                return kept
            return row

        try:
            return _run_index(index, prompt_entry)
        except ComfySegmentError as exc:
            return _failure(
                exc,
                {
                    **failed,
                    "output_path": None,
                    "comfy_prompt_id": exc.comfy_prompt_id,
                    "comfy_status": exc.comfy_status,
                    "comfy_error": exc.comfy_error,
                    "error": str(exc),
                },
            )
        except httpx.HTTPStatusError as exc:
            body = exc.response.text[:4000]
            return _failure(
                exc,
                {
                    **failed,
                    "output_path": None,
                    "comfy_status": "rejected",
                    "comfy_error": {"http_status": exc.response.status_code, "body": body},
                    "error": f"ComfyUI rejected the prompt (HTTP {exc.response.status_code}): {body}",
                },
            )
        except (
            FileNotFoundError,
            TimeoutError,
            httpx.HTTPError,
            json.JSONDecodeError,
            RuntimeError,
            TailExtractError,
        ) as exc:
            return _failure(exc, {**failed, "output_path": None, "error": str(exc)})

    resumed_at = datetime.now(timezone.utc).isoformat()
    if execution_mode == "chain":
        for i in run_indices:
            segment_results[i] = _run_index_safe(i, prompts[i])
            manifest["segments"] = list(segment_results)
            _write_manifest(manifest_file, manifest)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(_run_index_safe, i, prompts[i]): i for i in run_indices
            }
            for fut in as_completed(futures):
                idx = futures[fut]
                segment_results[idx] = fut.result()
                with progress_lock:
                    manifest["segments"] = list(segment_results)
                    _write_manifest(manifest_file, manifest)

    if not preserve_after_end and end_idx < count - 1:
        for i in range(end_idx + 1, count):
            segment_results[i] = {
                "index": i,
                "ok": False,
                "output_path": None,
                "error": "excluded because preserve_after_end was false",
            }

    ok_count = sum(1 for s in segment_results if s.get("ok"))
    master_path = project_dir / "master.mp4"
    stitched = False
    stitch_error: str | None = None
    if stitch and ok_count < count:
        stitch_error = f"{count - ok_count} of {count} segments failed; master not built"
    elif stitch:
        try:
            if execution_mode == "chain" and discard_frames > 0:
                for i, row in enumerate(segment_results):
                    if row.get("ok") and row.get("output_path"):
                        segment_results[i] = _trim_kept_segment(row)
            paths, missing = collect_segment_stitch_paths(segment_results)
            if missing:
                stitch_error = f"segment files missing on disk: {missing}"
            else:
                stitch_segments(paths, master_path)
                stitched = True
        except (OSError, RuntimeError, FileNotFoundError, ValueError, TailExtractError) as exc:
            stitch_error = str(exc)

    warnings = continuity_warnings(
        start=start_segment_index,
        end=end_idx,
        segment_count=count,
        preserve_after_end=preserve_after_end,
    )
    runs = list(manifest.get("runs") or [])
    runs.append(
        {
            "start_segment_index": start_segment_index,
            "end_segment_index": end_idx,
            "resumed_at": resumed_at,
            "comparison_job_id": comparison_job_id,
            "preserve_after_end": preserve_after_end,
        }
    )
    manifest["segments"] = segment_results
    manifest["stitched"] = stitched
    manifest["master_path"] = str(master_path) if stitched else None
    manifest["stitch_error"] = stitch_error
    manifest["continuity_warnings"] = warnings
    manifest["runs"] = runs
    manifest["last_start_segment_index"] = start_segment_index
    manifest["last_end_segment_index"] = end_idx
    _write_manifest(manifest_file, manifest)

    return {
        "project_id": pid,
        "manifest_path": str(manifest_file),
        "execution_mode": execution_mode,
        "segment_count": count,
        "start_segment_index": start_segment_index,
        "end_segment_index": end_idx,
        "totals": {
            "attempted": len(run_indices),
            "ok": sum(1 for i in run_indices if segment_results[i].get("ok")),
            "failed": sum(1 for i in run_indices if not segment_results[i].get("ok")),
            "ok_overall": ok_count,
        },
        "stitched": stitched,
        "stitch_error": stitch_error,
        "continuity_warnings": warnings,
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
