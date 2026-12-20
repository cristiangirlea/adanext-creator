"""Exercise Creator with Ada's actual stdio registry and synthetic data."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Supply the local Ada checkout")
    ada = Path(sys.argv[1]).resolve(strict=True)
    ff = os.environ.get("CREATOR_FFMPEG") or shutil.which("ffmpeg")
    if not ff:
        raise SystemExit("FFmpeg required")
    here = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="creator check ") as folder:
        subprocess.run([ff, "-v", "error", "-n", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4",
                        "-f", "lavfi", "-i", "sine=duration=4", "-c:v", "libx264",
                        Path(folder, "take.mp4")], check=True, timeout=60)
        subprocess.run(["go", "run", here / "ada.go", sys.executable, here.parent / "creator.py", folder],
                       cwd=ada, env=dict(os.environ, CREATOR_FFMPEG=ff), check=True, timeout=300)


if __name__ == "__main__":
    main()
