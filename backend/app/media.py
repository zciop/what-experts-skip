"""Turn a video into message parts, and check that the video reached the model."""

import base64
from pathlib import Path
from typing import Literal

from app.nebius import CallResult
from app.video import MAX_DURATION_S, extract_frames

MediaKind = Literal["video", "frames"]


def _data_url(path: Path, kind: str) -> str:
    return f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"


def text_part(text: str) -> dict:
    return {"type": "text", "text": text}


def video_parts(video: Path) -> list[dict]:
    return [{"type": "video_url", "video_url": {"url": _data_url(video, "video/mp4")}}]


def frame_parts(
    video: Path,
    folder: Path,
    interval_s: float = 1.0,
    ffmpeg: str = "",
    start_s: float = 0,
    end_s: float = MAX_DURATION_S,
) -> list[dict]:
    parts = [
        text_part("The video is given as still images. Each time label is for the next image.")
    ]
    frames = extract_frames(video, folder, interval_s, ffmpeg=ffmpeg, start_s=start_s, end_s=end_s)
    for frame in frames:
        parts.append(text_part(f"t={frame.time_s:.2f}s"))
        url = _data_url(frame.path, "image/jpeg")
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return parts


def media_received(result: CallResult, content: list[dict]) -> bool | None:
    """Compare the input token count with the text we sent. None means it cannot be told.

    A token covers at least one byte, so text alone cannot use more tokens than bytes.
    200 is spare room for the chat format.
    """
    if result.prompt_tokens is None:
        return None
    text_bytes = sum(len(part["text"].encode()) for part in content if part["type"] == "text")
    return result.prompt_tokens > text_bytes + 200
