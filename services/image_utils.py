"""Shared image validation and JPEG encoding."""
from io import BytesIO
from PIL import Image, ImageOps
from services.retrieval import LIMIT


def prepare(raw):
    if not raw or len(raw) > LIMIT:
        raise ValueError("请上传不超过 20 MB 的 JPG 或 PNG 图片。")
    try:
        with Image.open(BytesIO(raw)) as im:
            if im.format not in ("JPEG", "PNG") or im.width * im.height > 25000000:
                raise ValueError
            size = im.size
            im.thumbnail((1600, 1600))
            rgb = ImageOps.exif_transpose(im).convert("RGB")
            rgb.info.clear()
            return size, rgb
    except (OSError, ValueError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("图片无法解码或超过 2500 万像素限制。") from exc


def jpeg(image):
    out = BytesIO()
    image.save(out, format="JPEG", quality=90)
    return out.getvalue()


