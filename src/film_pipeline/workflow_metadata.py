from __future__ import annotations

from typing import Any


def extract_workflow_run_metadata(workflow: dict[str, Any]) -> dict[str, Any]:
    """Best-effort clip settings from a Comfy API workflow (Wan and generic nodes)."""
    width: int | None = None
    height: int | None = None
    frames: int | None = None
    fps: float | None = None
    steps: int | None = None

    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        if width is None and "width" in inputs:
            try:
                width = int(inputs["width"])
            except (TypeError, ValueError):
                pass
        if height is None and "height" in inputs:
            try:
                height = int(inputs["height"])
            except (TypeError, ValueError):
                pass
        for frame_key in ("num_frames", "frame_count", "length", "video_length"):
            if frames is None and frame_key in inputs:
                try:
                    frames = int(inputs[frame_key])
                except (TypeError, ValueError):
                    pass
        if fps is None and "fps" in inputs:
            try:
                fps = float(inputs["fps"])
            except (TypeError, ValueError):
                pass
        if steps is None and "steps" in inputs:
            try:
                steps = int(inputs["steps"])
            except (TypeError, ValueError):
                pass

    resolution: str | None = None
    if width is not None and height is not None:
        resolution = f"{width}x{height}"

    clip_length_s: float | None = None
    if frames is not None and fps is not None and fps > 0:
        clip_length_s = round(frames / fps, 3)

    out: dict[str, Any] = {}
    if width is not None:
        out["width"] = width
    if height is not None:
        out["height"] = height
    if frames is not None:
        out["clip_frames"] = frames
    if fps is not None:
        out["clip_fps"] = fps
    if clip_length_s is not None:
        out["clip_length_s"] = clip_length_s
    if resolution is not None:
        out["resolution"] = resolution
    if steps is not None:
        out["steps"] = steps
    return out
