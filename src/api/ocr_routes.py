import logging
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import APIRouter, File, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

from src.api.ocr_service import scan_product_image


logger = logging.getLogger(__name__)

MAX_IMAGE_SIZE = 10 * 1024 * 1024
IMAGE_READ_CHUNK_SIZE = 64 * 1024
MAX_IMAGE_PIXELS = 40_000_000
IMAGE_FORMATS = {
    ".jpg": ("JPEG", b"\xff\xd8\xff"),
    ".jpeg": ("JPEG", b"\xff\xd8\xff"),
    ".png": ("PNG", b"\x89PNG\r\n\x1a\n"),
    ".webp": ("WEBP", b"RIFF"),
}

router = APIRouter(
    prefix="/api/expiry",
    tags=["Expiry Management"],
)


async def _read_image_with_limit(image):
    chunks = []
    total_size = 0

    while True:
        read_size = min(
            IMAGE_READ_CHUNK_SIZE,
            MAX_IMAGE_SIZE + 1 - total_size,
        )
        chunk = await image.read(read_size)
        if not chunk:
            break

        total_size += len(chunk)
        if total_size > MAX_IMAGE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="Image size must not exceed 10 MiB.",
            )
        chunks.append(chunk)

    if not chunks:
        raise HTTPException(
            status_code=400,
            detail="Uploaded image is empty.",
        )

    return b"".join(chunks)


def _validate_image_content(extension, content):
    expected_format, expected_signature = IMAGE_FORMATS[extension]

    if extension == ".webp":
        signature_matches = (
            len(content) >= 12
            and content[:4] == expected_signature
            and content[8:12] == b"WEBP"
        )
    else:
        signature_matches = content.startswith(expected_signature)

    if not signature_matches:
        raise HTTPException(
            status_code=400,
            detail="Image content does not match the selected file type.",
        )

    try:
        with Image.open(BytesIO(content)) as uploaded_image:
            if uploaded_image.format != expected_format:
                raise HTTPException(
                    status_code=400,
                    detail="Image content does not match the selected file type.",
                )
            if uploaded_image.width * uploaded_image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(
                    status_code=400,
                    detail="Image dimensions are too large to process safely.",
                )
            uploaded_image.verify()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(
            status_code=400,
            detail="The uploaded image is malformed or unreadable.",
        ) from None


@router.post("/scan")
async def scan_expiry_image(image: UploadFile = File(...)):
    temporary_path = None

    try:
        extension = Path(image.filename or "").suffix.lower()
        if extension not in IMAGE_FORMATS:
            raise HTTPException(
                status_code=400,
                detail="Only JPG, JPEG, PNG and WEBP images are supported.",
            )

        content = await _read_image_with_limit(image)
        _validate_image_content(extension, content)

        with NamedTemporaryFile(suffix=extension, delete=False) as temporary_file:
            temporary_file.write(content)
            temporary_path = Path(temporary_file.name)

        try:
            return scan_product_image(str(temporary_path))
        except Exception:
            logger.exception("Expiry OCR processing failed")
            raise HTTPException(
                status_code=500,
                detail="OCR processing failed. Please try a clearer image or enter the values manually.",
            ) from None
    finally:
        if temporary_path and temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                logger.exception("Could not remove temporary OCR image")
        await image.close()
