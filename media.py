"""Render trusted local MP4s into fresh directories under an owner-selected workspace."""
import base64
from contextlib import ExitStack
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import textwrap

from schema import array, check, number, obj, text


def clock(frame):
    # A centisecond just before a selected frame still falls after the previous frame.
    m, c = divmod(frame * 100 // 30, 6000)
    return f"{m//60}:{m%60:02}:{c//100:02}.{c%100:02}"


def overlay(entries, portrait, frames):
    width, height, size, align, margin = (1080, 1920, 66, 2, 315) if portrait else (1280, 720, 88, 4, 50)
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
             "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
             "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
             "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             f"Style: Main,Arial,{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,"
             f"-1,0,0,0,100,100,0,0,1,6,2,{align},60,60,{margin},1",
             "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for start, end, words in entries:
        plain = re.sub(r"[{}\\]", " ", words)
        wraps = textwrap.wrap(" ".join(plain.split()), 24 if portrait else 16)
        if not wraps or len(wraps) > 4:
            raise ValueError("Use readable caption phrases of one to four lines and at least 0.01s")
        first, stop = [(micros(t) * 30 + 999_999) // 1_000_000 for t in (start, end)]
        if first >= min(frames, stop):
            raise ValueError("Extend or move this cue so it covers a video frame")
        message = r"\N".join(wraps)
        lines.append(f"Dialogue: 0,{clock(first)},{clock(stop)},Main,,0,0,0,,{message}")
    return ("\n".join(lines)+"\n").encode()


def read_cues(root, name):
    if not re.fullmatch(r"[\w .()-]+\.srt", name, re.IGNORECASE):
        raise ValueError("Use a plain SRT filename")
    source = root / name
    if source.is_symlink() or not source.is_file() or source.resolve().parent != root:
        raise ValueError("Choose a regular SRT in the workspace")
    with source.open("rb") as stream:
        raw = stream.read(1024*1024+1)
    if len(raw) > 1024*1024:
        raise ValueError("Subtitles exceed 1 MiB")
    def seconds(stamp):
        if not re.fullmatch(r"\d{2}:[0-5]\d:[0-5]\d,\d{3}", stamp):
            raise ValueError("Use SRT timestamps with milliseconds")
        return int(stamp[:2])*3600 + int(stamp[3:5])*60 + int(stamp[6:8]) + int(stamp[9:])/1000

    cues = []
    for block in re.split(r"\n\s*\n", raw.decode("utf-8-sig").replace("\r", "").strip()):
        lines = block.splitlines()
        if len(lines) < 3 or not lines[0].isdigit() or lines[1].count(" --> ") != 1:
            raise ValueError("Expected numbered SRT cues with text")
        if any(re.fullmatch(r"\s*\d+:\d+:\d+[,.]\d+\s+-->\s+\d+:\d+:\d+[,.]\d+\s*", line) for line in lines[2:]):
            raise ValueError("Expected numbered SRT cues with text")
        a, b = lines[1].split(" --> ")
        cues.append(dict(start=seconds(a), end=seconds(b), text=" ".join(lines[2:])))
    check(cues, cue_list)
    return cues


def export(root, staged):
    # No workspace deletions. A failed copy can leave files for the owner to inspect.
    directory = Path(tempfile.mkdtemp(prefix="creator-", dir=root))
    identity = directory.lstat()
    created = {}

    def verify():
        if directory.resolve() != directory or not os.path.samestat(identity, directory.lstat()):
            raise ValueError("Batch directory changed")
        for path, stat in created.items():
            if path.resolve() != path or not os.path.samestat(stat, path.lstat()):
                raise ValueError("Batch file changed")

    for name, stream in staged.items():
        path = directory / name
        stream.seek(0)
        verify()
        with path.open("xb") as target:
            created[path] = os.fstat(target.fileno())
            verify()
            shutil.copyfileobj(stream, target)
    verify()
    return dict(files=[path.relative_to(root).as_posix() for path in created])


def script_flag(ff):
    # FFmpeg 7 added file-backed option values. Older builds use filter_script.
    probe = subprocess.run([ff, "-version"], capture_output=True, timeout=10)
    if probe.returncode:
        raise ValueError("Cannot determine FFmpeg version")
    version = probe.stdout
    major = re.search(rb"libavfilter\s+(\d+)\.", version)
    return "-/filter:v" if major and int(major[1]) >= 10 else "-filter_script:v"


def micros(seconds):
    return round(seconds * 1_000_000)


def render(root, video, *, frames=None, clips=None, captions=(), focus=0.5, srt=None):
    if srt:
        if captions:
            raise ValueError("Choose inline captions or an SRT file")
        captions = read_cues(root, srt)
    if not re.fullmatch(r"[\w .()-]+\.mp4", video, re.IGNORECASE):
        raise ValueError("Give a plain MP4 filename in the media workspace")
    source = root / video
    if source.is_symlink() or not source.is_file() or source.resolve().parent != root:
        raise ValueError("Select an existing, regular MP4 in the workspace")
    ff = os.environ.get("CREATOR_FFMPEG") or shutil.which("ffmpeg")
    if not ff or not Path(ff).is_absolute():
        raise ValueError("Install FFmpeg or set CREATOR_FFMPEG to its absolute path")
    for item in (clips or []) + list(captions):
        if micros(item["end"]) - micros(item["start"]) < 10_000:
            raise ValueError("End must follow start by at least 0.01 seconds")
    if any(a["end"] > b["start"] for a, b in zip(captions, captions[1:])):
        raise ValueError("Order caption cues without overlaps")
    if any(not 1_000_000 <= micros(c["end"]) - micros(c["start"]) <= 180_000_000 for c in clips or []):
        raise ValueError("Choose clips between 1 and 180 seconds")
    flag = script_flag(ff)
    with ExitStack() as stack:
        staged = {}
        for i, job in enumerate(frames or clips, 1):
            start = job["at"] if frames else job["start"]
            args = [ff, "-nostdin", "-v", "error", "-n", "-progress", "pipe:2", "-ss", f"{start:.6f}",
                    "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0",
                    "-i", str(source), "-map", "0:v:0", "-map_metadata", "-1", "-map_chapters", "-1"]
            if frames:
                cues = [(0, 10, job["text"])]
                target = f"cover-{i}.jpg"
                filters = "setpts=PTS-STARTPTS,scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720"
                options = ["-frames:v", "1", "-q:v", "2", "-c:v", "mjpeg", "-f", "image2pipe"]
                expected = 1
            else:
                end = job["end"]
                cues = [(max(0, c["start"]-start), min(end, c["end"])-start)
                        + (c["text"],) for c in captions if c["end"] > start and c["start"] < end]
                target = f"clip-{i}.mp4"
                filters = ("fps=30:start_time=0,scale=1080:1920:force_original_aspect_ratio=increase,"
                           f"crop=1080:1920:(iw-ow)*{focus}:(ih-oh)/2")
                options = ["-map", "0:a:0?", "-t", f"{end-start:.6f}", "-c:v", "libx264",
                           "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                           "-bf", "0", "-movflags", "+frag_keyframe+empty_moov+default_base_moof", "-f", "mp4"]
                expected = ((micros(end)-micros(start))*30 + 500_000)//1_000_000
            if not frames and captions and not cues:
                raise ValueError("No matching captions within a selected clip")
            if cues:
                data = base64.b64encode(overlay(cues, not frames, expected)).decode("ascii")
                filters += r",subtitles=filename='data\:text/plain;base64," + data + "'"
            stream = stack.enter_context(tempfile.TemporaryFile())
            staged[target] = stream
            run = subprocess.run(args + [flag, "pipe:0", *options, "pipe:1"],
                                 input=(filters + ",setsar=1").encode("ascii"),
                                 stdout=stream, stderr=subprocess.PIPE, timeout=600, check=False)
            counts = re.findall(rb"(?m)^frame=\s*(\d+)", run.stderr)
            if run.returncode or not os.fstat(stream.fileno()).st_size or not counts or int(counts[-1]) != expected:
                raise ValueError("Render failed. Check video length and FFmpeg libass and x264 support")
        return export(root, staged)


time = number(0, 86400, "number")
cue_list = array(obj(start=time, end=time, text=text(120)), 10000)
file = text(180, "Trusted MP4 basename, no directories")
TOOLS = {
    "thumbnails": (render, "Create 1280x720 JPEG covers from chosen video seconds and short overlays.",
                   obj(video=file, frames=array(obj(at=time, text=text(48)), 6))),
    "shorts": (render, "Cut portrait MP4s. Supply windows and optional caption cues in original seconds. "
               "Set horizontal focus from 0 (left) to 1 (right).",
               obj(video=file, clips=array(obj(start=time, end=time), 8),
                   captions_=cue_list, srt_=text(180),
                   focus_=number(0, 1, "number"))),
}
