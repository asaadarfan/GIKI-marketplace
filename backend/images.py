"""Validation and storage of uploaded listing photos.

Every upload is decoded and re-encoded with Pillow: this rejects anything that
is not a real image, strips EXIF metadata (GPS location etc.), fixes phone
rotation and bounds the stored size.
"""
import os
import uuid
from io import BytesIO

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

from .utils import ApiError

Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse decompression bombs
ALLOWED_FORMATS = {"JPEG", "PNG"}   # judged by the decoded content, not the file name (FR-10)
UPLOAD_URL_PREFIX = "/uploads/"


def _process(file_storage):
    cfg = current_app.config
    data = file_storage.read(cfg["MAX_IMAGE_BYTES"] + 1)
    if len(data) > cfg["MAX_IMAGE_BYTES"]:
        raise ApiError(400, f"Each photo must be under {cfg['MAX_IMAGE_BYTES'] // (1024 * 1024)} MB.",
                       {"images": "Photo too large."})
    if not data:
        raise ApiError(400, "One of the photos is empty.", {"images": "Empty photo."})
    try:
        with Image.open(BytesIO(data)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise ApiError(400, "Photos must be JPEG or PNG images.", {"images": "Only JPEG or PNG photos are accepted."})
        img = Image.open(BytesIO(data))
        img.seek(0)
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
        side = cfg["IMAGE_MAX_SIDE"]
        img.thumbnail((side, side), Image.LANCZOS)
        return img
    except ApiError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise ApiError(400, "One of the files is not a valid image.", {"images": "Invalid image."})


def save_images(files):
    """Validate all files first, then write them. Returns list of public URLs."""
    processed = [_process(f) for f in files]
    upload_dir = current_app.config["UPLOAD_DIR"]
    os.makedirs(upload_dir, exist_ok=True)
    urls = []
    try:
        for img in processed:
            name = f"{uuid.uuid4().hex}.jpg"
            img.save(os.path.join(upload_dir, name), "JPEG", quality=85, optimize=True)
            urls.append(UPLOAD_URL_PREFIX + name)
    except Exception:
        delete_image_files(urls)
        raise
    return urls


def delete_image_files(urls):
    """Delete stored uploads. Seed/stock images (not under /uploads/) are never touched."""
    upload_dir = current_app.config["UPLOAD_DIR"]
    for url in urls:
        if not url or not url.startswith(UPLOAD_URL_PREFIX):
            continue
        name = os.path.basename(url[len(UPLOAD_URL_PREFIX):])
        path = os.path.join(upload_dir, name)
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            current_app.logger.warning("Could not delete upload %s", path)
