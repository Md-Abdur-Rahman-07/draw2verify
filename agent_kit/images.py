"""Upload image validation and normalisation.

Shared by the UI upload route and the evaluation runner so seed images go
through exactly the same checks and RGB conversion as a user upload.
"""
import io

from PIL import Image, UnidentifiedImageError

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 25_000_000
FORMATS = ('PNG', 'JPEG', 'WEBP')
NAME_CHARS = 120


def image_name(filename):
    """Sanitized basename of an uploaded file (None when empty)."""
    return (filename or '').replace('\\', '/').rsplit('/', 1)[-1] \
        .strip()[:NAME_CHARS] or None


def normalize_image(raw):
    """Validate raw upload bytes; return an RGB Pillow image.

    Raises ValueError with the same messages as the upload route.
    """
    if len(raw) > MAX_BYTES:
        raise ValueError('Image exceeds 10 MB')
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in FORMATS:
                raise ValueError('Use PNG, JPG or WebP')
            if im.width * im.height > MAX_PIXELS:
                raise ValueError('Image exceeds 25 megapixels')
            im.load()
            return im.convert('RGB')
    except (UnidentifiedImageError, OSError,
            Image.DecompressionBombError) as exc:
        raise ValueError('Invalid image') from exc
