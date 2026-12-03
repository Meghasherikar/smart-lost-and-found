import os
import uuid
from PIL import Image, UnidentifiedImageError
from flask import current_app
from werkzeug.utils import secure_filename


def allowed_image_file(filename: str) -> bool:
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    allowed = current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", {"jpg", "jpeg", "png", "webp"})
    return ext in allowed


def save_uploaded_image(file_storage, prefix: str) -> str:
    """Validate and save an uploaded image safely into UPLOAD_FOLDER.

    Returns the relative URL path (e.g. '/uploads/item-1-abc12345.png').
    Raises ValueError if validation fails.
    """
    if not file_storage or not file_storage.filename:
        raise ValueError("No image file provided.")

    safe_orig = secure_filename(file_storage.filename)
    if not allowed_image_file(safe_orig):
        raise ValueError("Invalid image format. Allowed types: JPG, JPEG, PNG, WebP.")

    ext = safe_orig.rsplit(".", 1)[1].lower()
    if ext == "jpeg":
        ext = "jpg"

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)

    unique_name = f"{prefix}-{uuid.uuid4().hex[:10]}.{ext}"
    target_path = os.path.join(upload_dir, unique_name)

    # Verify image integrity using Pillow before committing to disk
    file_storage.stream.seek(0)
    try:
        with Image.open(file_storage.stream) as img:
            img.verify()
    except (UnidentifiedImageError, Exception) as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc

    file_storage.stream.seek(0)
    file_storage.save(target_path)
    return f"/uploads/{unique_name}"
