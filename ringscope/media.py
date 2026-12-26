"""Constrained image and local MP4 decoding. No network media sources."""

import base64
import io
from collections.abc import Iterator
from pathlib import Path

import av
import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 25 * 1024 * 1024
MAX_FRAMES = 360


def validate(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ValueError("Datei ist größer als 25 MiB.")
    if data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        return "image"
    if data[4:8] == b"ftyp":
        return "video"
    raise ValueError("Erwartet werden PNG, JPEG oder MP4.")


def read_media(path: Path) -> bytes:
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Unzulässige Datei")
    return path.read_bytes()


def image(data: bytes) -> np.ndarray:
    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]) as source:
            if source.width * source.height > 4096000 or min(source.size) < 96:
                raise ValueError("Bildgröße außerhalb des Prüfbereichs.")
            return np.array(ImageOps.exif_transpose(source).convert("RGB"))
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("Bilddatei nicht lesbar.") from exc


def frames(data: bytes) -> Iterator[tuple[float, np.ndarray]]:
    try:
        with av.open(
            io.BytesIO(data),
            format="mov",
            options={"enable_drefs": "0", "use_absolute_path": "0", "protocol_whitelist": "pipe"},
        ) as file:
            if len(file.streams.video) != 1:
                raise ValueError("Genau eine Videospur erforderlich.")
            stream = file.streams.video[0]
            if stream.codec_context.name not in ("h264", "mpeg4", "hevc"):
                raise ValueError("Video-Codec nicht unterstützt.")
            if (
                not (96 <= stream.width <= 1920 and 96 <= stream.height <= 1080)
                or stream.frames > MAX_FRAMES
            ):
                raise ValueError("Maximal 360 Bilder bis 1920 × 1080.")
            stream.thread_count = 2
            fps = float(stream.average_rate or 12)
            if not 1 <= fps <= 60:
                raise ValueError("Nicht unterstützte Bildrate.")
            for i, frame in enumerate(file.decode(stream)):
                if i >= MAX_FRAMES or (frame.width, frame.height) != (stream.width, stream.height):
                    raise ValueError("Video ist zu lang oder wechselt die Auflösung.")
                current = frame.time if frame.time is not None else i / fps
                yield round(float(current), 4), frame.to_ndarray(format="rgb24")
    except (av.error.FFmpegError, OverflowError, ZeroDivisionError) as exc:
        raise ValueError("Videodatei nicht lesbar.") from exc


def webp(pixels: np.ndarray, quality: int = 78) -> str:
    raw = cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR) if pixels.ndim == 3 else pixels
    ok, encoded = cv2.imencode(".webp", raw, [cv2.IMWRITE_WEBP_QUALITY, quality])
    if not ok:
        raise RuntimeError("Cannot create preview")
    return "data:image/webp;base64," + base64.b64encode(encoded).decode("ascii")


def overlay(gray: np.ndarray, heat: np.ndarray) -> np.ndarray:
    strength = (heat / 0.65).clip(0, 1)
    color = cv2.applyColorMap((strength * 255).astype(np.uint8), cv2.COLORMAP_TURBO)[:, :, ::-1]
    weight = (0.13 + 0.73 * strength)[..., None]
    return (gray[..., None] * (1 - weight) + color * weight).clip(0, 255).astype(np.uint8)
