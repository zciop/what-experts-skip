import shutil
import subprocess

import imageio_ffmpeg


def find_ffmpeg(configured: str = "") -> str:
    """Use FFMPEG_PATH, then ffmpeg on PATH, then the copy bundled with imageio-ffmpeg."""
    return configured or shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()


def ffmpeg_works(configured: str = "") -> bool:
    try:
        result = subprocess.run(
            [find_ffmpeg(configured), "-version"], capture_output=True, timeout=10, check=False
        )
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0
