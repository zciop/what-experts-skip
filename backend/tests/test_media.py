import subprocess

import pytest

from app.ffmpeg import find_ffmpeg
from app.media import frame_parts, media_received, text_part, video_parts
from app.nebius import CallResult


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "a.mp4"
    source = "color=s=64x64:r=10:d=6"
    command = [find_ffmpeg(), "-v", "error", "-nostdin", "-f", "lavfi", "-i", source]
    subprocess.run([*command, "-pix_fmt", "yuv420p", str(path)], check=True, timeout=60)
    return path


def labels(parts):
    return [p["text"] for p in parts if p.get("text", "").startswith("t=")]


def test_video_is_sent_as_one_part(video):
    (part,) = video_parts(video)
    assert part["type"] == "video_url"
    assert part["video_url"]["url"].startswith("data:video/mp4;base64,")


def test_frames_can_cover_only_a_part_of_the_video(video, tmp_path):
    parts = frame_parts(video, tmp_path / "f", 0.5, start_s=2, end_s=3)
    assert labels(parts) == ["t=2.00s", "t=2.50s", "t=3.00s"]
    assert sum(p["type"] == "image_url" for p in parts) == 3


def test_media_received_compares_tokens_with_text():
    content = [text_part("x" * 100)]
    assert media_received(CallResult("ok", prompt_tokens=300), content) is False
    assert media_received(CallResult("ok", prompt_tokens=301), content) is True
    assert media_received(CallResult("ok"), content) is None
