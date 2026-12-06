"""Frame reading through ffmpeg, cropped at decode time."""

import json
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction

import numpy as np


@dataclass(frozen=True)
class Crop:
    x: int
    y: int
    w: int
    h: int


def keyframe_times(video: str) -> list[float]:
    """Times of the keyframes (one per second in the OBS profile), from the
    packet flags: nothing is decoded (under a second on a 16 min recording,
    against ~16 s decoding the keyframes; the same times on every recording)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "packet=pts_time,flags", "-of", "csv=p=0", video],
                         check=True, capture_output=True, text=True).stdout
    times = []
    for line in out.splitlines():
        pts, _, flags = line.partition(",")
        if "K" in flags and pts:
            times.append(float(pts))
    return sorted(times)


def probe_fps(path: str) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=avg_frame_rate", "-of", "json", path],
        check=True, capture_output=True, text=True,
    ).stdout
    return float(Fraction(json.loads(out)["streams"][0]["avg_frame_rate"]))


def probe_frames(path: str) -> int:
    """Number of frames, from the container duration (may be one or two over)."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
        check=True, capture_output=True, text=True,
    ).stdout
    return int(np.ceil(float(json.loads(out)["format"]["duration"]) * probe_fps(path)))


def read_frames(path: str, crop: Crop, start: float = 0.0,
                duration: float | None = None, every: int = 1,
                count: int | None = None) -> Iterator[np.ndarray]:
    """Yield BGR frames of the cropped region: frame 0, every, 2*every, ...
    (at most `count` of them)."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start:
        cmd += ["-ss", f"{start}"]
    cmd += ["-i", path]
    if duration is not None:
        cmd += ["-t", f"{duration}"]
    vf = f"crop={crop.w}:{crop.h}:{crop.x}:{crop.y}"
    if every > 1:
        vf += f",select=not(mod(n\\,{every}))"
    if count is not None:
        cmd += ["-frames:v", str(count)]
    cmd += ["-an", "-vf", vf, "-fps_mode", "passthrough",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    size = crop.w * crop.h * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    assert proc.stdout is not None
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(crop.h, crop.w, 3)
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
