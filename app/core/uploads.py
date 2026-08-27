"""Bild-Upload-Validierung: Magic-Byte-Sniffing + Größenlimit (KISS, keine neue Dependency)."""

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}


def _has_iso_bmff(data: bytes, brand: bytes) -> bool:
    """ISO BMFF (typisch HEIC/HEIF): beginnt mit size+'ftyp' und enthält das Marken-Box-Brand."""
    return (
        len(data) > 12
        and data[4:8] == b"ftyp"
        and brand in data[8:24]
    )


def sniff_image_ext(data: bytes) -> str | None:
    """Erkennt den Bildtyp an den ersten Bytes — unabhängig vom (fälschbaren) Dateinamen."""
    if data.startswith(b"\xff\xd8"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    # HEIC/HEIF/AVIF sind ISO-Base-Media-Dateien; Brands anhand Magic-Bytes unterscheiden.
    if _has_iso_bmff(data, b"heic") or _has_iso_bmff(data, b"heix") or _has_iso_bmff(data, b"heif"):
        return ".heic"
    if _has_iso_bmff(data, b"mif1") or _has_iso_bmff(data, b"avif"):
        return ".heif"
    return None
