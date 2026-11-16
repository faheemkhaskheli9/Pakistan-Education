import json
import shutil
import subprocess


def probe_duration(path):
    """Duration in seconds using ffprobe, or None if ffprobe is missing or the file is unreadable."""
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
            capture_output=True, text=True, timeout=60, check=True,
        ).stdout
        return round(float(json.loads(out)["format"]["duration"]))
    except (subprocess.SubprocessError, KeyError, ValueError, OSError):
        return None


def to_mp4(source, target):
    """Convert to H.264/AAC MP4 (max 1280 px wide) as required by Facebook, Instagram and TikTok."""
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", source,
         "-vf", "scale='min(1280,iw)':-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-ar", "44100", "-movflags", "+faststart", target],
        check=True, capture_output=True, timeout=3 * 3600,
    )
