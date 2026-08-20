"""Bild-Upload-Validierung: Magic-Byte-Sniffing + Größenlimit (KISS, keine neue Dependency)."""

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def sniff_image_ext(data: bytes) -> str | None:
    """Erkennt den Bildtyp an den ersten Bytes — unabhängig vom (fälschbaren) Dateinamen."""
    if data.startswith(b"\xff\xd8"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None
