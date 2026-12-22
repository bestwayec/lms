"""Verify the built production Linux container runtime inside Docker.

Validates inside the built image:
1. Built React SPA files at /app/spa (index.html + hashed JS bundle assets).
2. PyAV (`av`) availability with libopus/webm/ogg container codecs and muxers.
3. Genuine WAV, OGG/Opus, WebM/Opus, and MediaRecorder-style blob decoding
   through `apps.speaking.audio_verify.inspect_uploaded_audio`.
4. Django settings boot, `manage.py check`, and fresh `migrate --noinput`.
5. Celery app configuration and task autodiscovery.
6. Private media protection through ``apps.core.private_files.private_file_response``:
   hardened headers and exact bytes, refusal of non-private storage paths, Range 206,
   X-Accel-Redirect mode, and anonymous denial of the private audio download API.
"""

from __future__ import annotations

import glob
import io
import math
import os
import struct
import sys
import wave
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
os.environ.setdefault("SECRET_KEY", "ci-container-runtime-verify-key")
os.environ.setdefault("CELERY_BROKER_URL", "memory://")
os.environ.setdefault("CELERY_RESULT_BACKEND", "cache+memory://")
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "True")

# Clean any leftover sqlite file in /app before fresh migration test
_dev_db = Path("/app/db.sqlite3")
if _dev_db.exists():
    _dev_db.unlink()


def _synth_pcm(seconds: float = 1.5, rate: int = 48000) -> tuple[bytes, int]:
    samples = int(seconds * rate)
    buf = bytearray()
    for i in range(samples):
        val = int(12000 * math.sin(2.0 * math.pi * 440.0 * i / rate))
        buf += struct.pack("<h", val)
    return bytes(buf), rate


def main() -> int:
    import av  # type: ignore[import-not-found]
    import django

    # 1. React SPA bundle check
    spa_index = Path("/app/spa/index.html")
    assert spa_index.is_file(), f"Missing SPA entrypoint at {spa_index}"
    js_assets = glob.glob("/app/spa/assets/*.js")
    assert js_assets, "Missing built JS bundles under /app/spa/assets/"

    # 1b. Unicode font for printable exams (Uzbek Latin/Cyrillic, ʻ ʼ)
    from apps.tests.print_service import FONT_NAME, font_available

    assert font_available(), "DejaVu Sans is missing: printable exam PDFs would not render Cyrillic"

    # 1c. Local OCR (Tesseract + Uzbek/Russian/English packs) and Poppler (pdftoppm) for scanned RASH PDFs
    import shutil
    from apps.essays.ocr import _tesseract_languages

    pdftoppm_bin = shutil.which("pdftoppm")
    tesseract_bin = shutil.which("tesseract")
    assert pdftoppm_bin, "pdftoppm (poppler-utils) is missing from production image"
    assert tesseract_bin, "tesseract (tesseract-ocr) is missing from production image"
    langs = _tesseract_languages(tesseract_bin)
    for required_lang in ("eng", "rus", "uzb", "uzb_cyrl"):
        assert required_lang in langs, f"Missing Tesseract language pack '{required_lang}' (available: {sorted(langs)})"

    # 2. PyAV codecs & container formats
    assert getattr(av, "__version__", ""), "PyAV __version__ empty"
    codecs = getattr(av, "codecs_available", set())
    formats = getattr(av, "formats_available", set())
    assert "opus" in codecs or "libopus" in codecs, f"Opus codec unavailable: {sorted(codecs)[:10]}"
    for fmt in ("webm", "ogg"):
        assert fmt in formats, f"{fmt} container format unavailable"

    # 3. Django boot, system check & clean SQLite migration
    django.setup()
    from django.conf import settings
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from django.test import Client, RequestFactory

    call_command("check")
    call_command("migrate", "--noinput", verbosity=0)

    # 4. Celery app & task discovery
    from config.celery import app as celery_app

    celery_app.loader.import_default_modules()
    task_names = sorted(t for t in celery_app.tasks if not t.startswith("celery."))
    assert len(task_names) >= 3, f"Expected registered project Celery tasks, got: {task_names}"

    # 5. Private media isolation (apps.core.private_files.private_file_response)
    from django.core.files.storage import default_storage
    from django.db import models
    from django.db.models.fields.files import FieldFile
    from django.http import Http404
    from django.test import override_settings

    from apps.core.private_files import is_private_media_name, private_file_response

    probe = b"private-media-probe-" * 8
    private_name = default_storage.save("speaking/audio/ci-probe.webm", io.BytesIO(probe))
    public_name = default_storage.save("ci-public-probe.webm", io.BytesIO(probe))
    file_field = models.FileField(storage=default_storage)
    private_file = FieldFile(None, file_field, private_name)
    public_file = FieldFile(None, file_field, public_name)
    rf = RequestFactory()

    assert is_private_media_name(private_name), private_name
    assert not is_private_media_name(public_name), public_name

    resp = private_file_response(private_file, download_name="probe.webm", request=rf.get("/"))
    assert resp.status_code == 200, f"Unexpected private file response: {resp.status_code}"
    assert b"".join(resp.streaming_content) == probe, "Private file body mismatch"
    expected_headers = {
        "Cache-Control": "private, no-store, max-age=0",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    for header, value in expected_headers.items():
        assert resp.get(header) == value, f"{header}={resp.get(header)!r}"
    assert resp["Content-Disposition"].startswith("inline;"), resp["Content-Disposition"]

    # The helper must refuse storage paths outside the private prefixes.
    try:
        private_file_response(public_file, request=rf.get("/"))
    except Http404:
        pass
    else:
        raise AssertionError("private_file_response served a non-private storage path")

    # Range requests stream 206 Partial Content with the requested bytes.
    ranged = private_file_response(private_file, request=rf.get("/", HTTP_RANGE="bytes=0-9"))
    assert ranged.status_code == 206, f"Range probe status {ranged.status_code}"
    assert ranged["Content-Range"] == f"bytes 0-9/{len(probe)}", ranged["Content-Range"]
    assert b"".join(ranged.streaming_content) == probe[:10]

    # With nginx X-Accel configured Django sends no bytes, only the internal path.
    with override_settings(PRIVATE_MEDIA_ACCEL_PREFIX="/_private_media"):
        accel = private_file_response(private_file)
    assert accel["X-Accel-Redirect"] == f"/_private_media/{private_name}", accel["X-Accel-Redirect"]
    assert accel.content == b"" and accel["Cache-Control"].startswith("private"), "X-Accel leak"

    default_storage.delete(private_name)
    default_storage.delete(public_name)

    # The authenticated private download endpoint denies anonymous requests.
    # Development settings only allow localhost hosts; "testserver" would be a 400.
    client = Client(HTTP_HOST="localhost")
    anon_audio = client.get("/api/v1/files/speaking/1/audio/")
    assert anon_audio.status_code in (401, 403), (
        f"Expected unauthenticated private audio denial, got {anon_audio.status_code}"
    )

    # 6. Audio verification via apps.speaking.audio_verify
    from apps.speaking.audio_verify import InvalidSpeakingAudio, inspect_uploaded_audio

    pcm, rate = _synth_pcm(1.5, 48000)

    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)
    wav_info = inspect_uploaded_audio(
        SimpleUploadedFile("probe.wav", wav_buf.getvalue(), content_type="audio/wav")
    )
    assert wav_info["is_verified_audio"] and 1400 <= wav_info["decoded_duration_ms"] <= 1600, wav_info

    def _mux_and_verify(container_fmt: str, ext: str, ctype: str, upload_name: str | None = None) -> dict:
        out_path = Path(f"/tmp/container_probe.{ext}")
        with av.open(str(out_path), mode="w", format=container_fmt) as container:
            stream = container.add_stream("libopus", rate=rate)
            stream.layout = "mono"
            frame_size = 960
            pts = 0
            for start in range(0, len(pcm) // 2, frame_size):
                chunk = pcm[start * 2 : (start + frame_size) * 2].ljust(frame_size * 2, b"\x00")
                frame = av.AudioFrame(format="s16", layout="mono", samples=frame_size)
                frame.sample_rate = rate
                frame.pts = pts
                pts += frame_size
                frame.planes[0].update(chunk)
                for pkt in stream.encode(frame):
                    container.mux(pkt)
            for pkt in stream.encode(None):
                container.mux(pkt)
        raw_bytes = out_path.read_bytes()
        info = inspect_uploaded_audio(
            SimpleUploadedFile(upload_name or f"probe.{ext}", raw_bytes, content_type=ctype)
        )
        assert info["is_verified_audio"] and 1300 <= info["decoded_duration_ms"] <= 1700, (
            container_fmt,
            info,
        )
        return info

    ogg_info = _mux_and_verify("ogg", "ogg", "audio/ogg")
    webm_info = _mux_and_verify("webm", "webm", "audio/webm")
    browser_blob_info = _mux_and_verify(
        "webm", "webm", "audio/webm;codecs=opus", upload_name="recording"
    )

    # Confirm non-audio binary garbage is rejected
    rejected = False
    try:
        inspect_uploaded_audio(
            SimpleUploadedFile("bad.webm", b"NOT_AUDIO_PAYLOAD_" * 16, content_type="audio/webm")
        )
    except InvalidSpeakingAudio:
        rejected = True
    assert rejected, "Invalid garbage upload was not rejected by audio_verify"

    print(
        "CONTAINER VERIFY OK: "
        f"av={av.__version__} "
        f"wav={wav_info['decoded_duration_ms']}ms "
        f"ogg={ogg_info['decoded_duration_ms']}ms "
        f"webm={webm_info['decoded_duration_ms']}ms "
        f"blob={browser_blob_info['decoded_duration_ms']}ms "
        f"spa_js={len(js_assets)} "
        "private_media=ok "
        f"pdf_font={FONT_NAME} "
        f"tasks={len(task_names)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
