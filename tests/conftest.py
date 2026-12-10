"""Test fixtures. All media is generated here with FFmpeg's built-in sources,
so every file used in testing is self-made and authorized."""
from __future__ import annotations

import functools
import http.server
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@pytest.fixture(scope="session")
def media(tmp_path_factory) -> dict[str, Path]:
    d = tmp_path_factory.mktemp("media")
    m = {}
    # 44.1 kHz / 16-bit stereo: 1 kHz left, 1 kHz right (3 s), with title/artist tags.
    m["wav16"] = d / "tone 44k16.wav"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=3:r=44100", "-f", "lavfi", "-i", "sine=f=1000:d=3:r=44100",
       "-filter_complex", "[0][1]amerge=inputs=2", "-c:a", "pcm_s16le",
       "-metadata", "title=Test Tone", "-metadata", "artist=CueReady Lab", str(m["wav16"]))
    # 96 kHz / 24-bit mono FLAC, 440 Hz.
    m["flac96"] = d / "a440_96k.flac"
    ff("-f", "lavfi", "-i", "sine=f=440:d=2:r=96000", "-c:a", "flac", "-sample_fmt", "s32",
       "-bits_per_raw_sample", "24", str(m["flac96"]))
    # 48 kHz 32-bit float WAV.
    m["wavf32"] = d / "float.wav"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=2:r=48000", "-ac", "2", "-c:a", "pcm_f32le", str(m["wavf32"]))
    # Video with AAC audio (like a phone recording).
    m["mp4"] = d / "clip.mp4"
    ff("-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:d=3", "-f", "lavfi", "-i", "sine=f=1000:d=3:r=48000",
       "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(m["mp4"]))
    # Opus in WebM: the format YouTube usually serves as "bestaudio".
    m["webm"] = d / "stream.webm"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=3:r=48000", "-ac", "2", "-c:a", "libopus", "-b:a", "128k", str(m["webm"]))
    # MP3 with embedded cover art.
    cover = d / "cover.png"
    ff("-f", "lavfi", "-i", "color=c=orange:s=300x300:d=1", "-frames:v", "1", str(cover))
    m["mp3cover"] = d / "song (Official Video).mp3"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=3:r=44100", "-i", str(cover), "-map", "0:a", "-map", "1:v",
       "-c:a", "libmp3lame", "-b:a", "192k", "-c:v", "png", "-disposition:v", "attached_pic",
       "-id3v2_version", "3", "-metadata", "title=Song (Official Video)", "-metadata", "artist=Band", str(m["mp3cover"]))
    # AC-3 (no standalone container for "Original": should fall back to FLAC).
    m["ac3"] = d / "surround.ac3"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=2:r=48000", "-ac", "6", "-c:a", "ac3", str(m["ac3"]))
    # A tiny signal below 16-bit resolution, stored at 24-bit (dither test).
    m["tiny24"] = d / "tiny24.wav"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=1:r=48000", "-af", "volume=0.00001", "-c:a", "pcm_s24le", str(m["tiny24"]))
    # A playlist that tries to make FFmpeg read a local file: must be refused.
    m["evil"] = d / "evil.m3u8"
    m["evil"].write_text("#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nfile:///etc/passwd\n#EXT-X-ENDLIST\n")
    # A well-formed HLS playlist pointing at a local segment: readable, but must still be refused.
    ff("-f", "lavfi", "-i", "sine=d=3", "-c:a", "aac", str(d / "seg.ts"))
    m["hls"] = d / "local.m3u8"
    m["hls"].write_text("#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:3\n#EXTINF:3.0,\nseg.ts\n#EXT-X-ENDLIST\n")
    # Sources louder than full scale (float WAV +1.85 dBFS after the -3 dB upmix; Opus decoding above 0 dBFS).
    m["hot_float"] = d / "hot_float.wav"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=2:r=48000", "-af", "volume=14", "-ac", "2", "-c:a", "pcm_f32le", str(m["hot_float"]))
    m["hot_opus"] = d / "hot.opus"
    ff("-i", str(m["hot_float"]), "-c:a", "libopus", "-b:a", "128k", str(m["hot_opus"]))
    # Rates MP3 320 kbps cannot use directly.
    m["rate22k"] = d / "r22.wav"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=2:r=22050", "-c:a", "pcm_s16le", str(m["rate22k"]))
    m["rate37k"] = d / "r37.wav"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=2:r=37800", "-c:a", "pcm_s16le", str(m["rate37k"]))
    # 8-bit AIFF (pcm_s8).
    m["aiff8"] = d / "eight.aiff"
    ff("-f", "lavfi", "-i", "sine=f=1000:d=1:r=22050", "-c:a", "pcm_s8", str(m["aiff8"]))
    # Not media at all.
    m["text"] = d / "notes.txt"
    m["text"].write_text("hello")
    return m


@pytest.fixture(scope="session")
def media_server(media):
    """Serves the test media over HTTP on 127.0.0.1, standing in for a remote host."""
    root = next(iter(media.values())).parent
    (root / "page.html").write_text("<html><body>Not media</body></html>")
    handler = functools.partial(_QuietHandler, directory=str(root))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def wait_for(client, job_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("done", "error", "cancelled"):
            return j
        time.sleep(0.1)
    raise AssertionError(f"job {job_id} did not finish: {j}")
