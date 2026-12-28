import subprocess

import pytest

from app.ffmpeg import find_ffmpeg
from app.nebius import MAX_VIDEO_URL_CHARS
from app.video import VideoError, extract_frames, inspect, prepare_clip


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


def test_a_heavy_video_becomes_small_enough_for_one_request(tmp_path):
    source, target = tmp_path / "in.mp4", tmp_path / "out.mp4"
    noise = "testsrc2=s=1920x1080:r=30:d=125,noise=alls=40:allf=t"
    make = [find_ffmpeg(), "-v", "error", "-nostdin", "-f", "lavfi", "-i", noise, "-t", "22"]
    make += ["-f", "lavfi", "-i", "sine", "-shortest", "-metadata", "location=+37.5+127.0/"]
    subprocess.run([*make, "-preset", "ultrafast", str(source)], check=True, timeout=120)
    prepare_clip(source, target, 1, 20, only_mp4=True)
    info = inspect(target)
    assert info.duration_s == pytest.approx(20, abs=0.2)
    assert (info.width, info.height) == (1280, 720)
    # The rate, scaled to two minutes and base64, has to fit the documented limit.
    assert info.size_bytes * (120 / info.duration_s) * 4 / 3 < MAX_VIDEO_URL_CHARS
    found = subprocess.run([find_ffmpeg(), "-i", str(target)], capture_output=True, text=True)
    assert "Audio" not in found.stderr and "location" not in found.stderr


def test_a_playlist_is_not_opened(tmp_path):
    fake = tmp_path / "fake.mp4"
    fake.write_text("#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:9/a.ts\n", encoding="utf-8")
    with pytest.raises(VideoError):
        inspect(fake)
    with pytest.raises(VideoError):
        prepare_clip(fake, tmp_path / "out.mp4", 0, 5, only_mp4=True)
