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
