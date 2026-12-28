import subprocess

import pytest

from app.ffmpeg import find_ffmpeg
from app.video import VideoError, extract_frames, inspect


def make(path, source, *options):
    command = [find_ffmpeg(), "-v", "error", "-nostdin", "-f", "lavfi", "-i", source]
    subprocess.run([*command, "-pix_fmt", "yuv420p", *options, str(path)], check=True, timeout=60)
    return path


def test_inspect_reads_the_basic_facts(tmp_path):
    video = make(tmp_path / "a.mp4", "color=c=black:s=320x240:r=10:d=3")
    info = inspect(video)
    assert (info.width, info.height, info.fps) == (320, 240, 10)
    assert info.duration_s == pytest.approx(3, abs=0.1)
    assert info.size_bytes == video.stat().st_size


def test_two_minutes_is_allowed_and_longer_is_refused(tmp_path):
    assert inspect(make(tmp_path / "ok.mp4", "color=s=64x64:r=1:d=120")).duration_s == 120
    with pytest.raises(VideoError, match="limit is 120"):
        inspect(make(tmp_path / "long.mp4", "color=s=64x64:r=1:d=121"))


def test_unusable_files_are_refused(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    sound = make(tmp_path / "sound.mp4", "sine=d=1")
    other = tmp_path / "clip.mov"
    other.write_bytes(b"")
    for path in (broken, sound, other, tmp_path / "missing.mp4"):
        with pytest.raises(VideoError):
            inspect(path)


def test_frame_times_match_the_picture(tmp_path):
    # Black before 2 s, white from 2 s on.
    source = "color=c=black:s=64x64:r=10:d=4,drawbox=c=white:t=fill:enable='gte(t,2)'"
    frames = extract_frames(make(tmp_path / "a.mp4", source), tmp_path / "frames", 1.0)
    assert [f.time_s for f in frames] == pytest.approx([0, 1, 2, 3], abs=0.01)

    def brightness(path):
        command = [find_ffmpeg(), "-v", "error", "-i", str(path), "-f", "rawvideo"]
        out = subprocess.run([*command, "-pix_fmt", "gray", "-"], capture_output=True, check=True)
        return sum(out.stdout) / len(out.stdout)

    assert [brightness(f.path) > 128 for f in frames] == [False, False, True, True]
