import os
import uuid
import qrcode
from flask import current_app


def ensure_item_qr(item, base_url: str = "") -> str:
    """Generate and persist a unique QR identifier and PNG image for an item."""
    if not item.qr_code:
        item.qr_code = f"SLF-{item.id}-{uuid.uuid4().hex[:8].upper()}"

    qr_dir = current_app.config["QR_FOLDER"]
    os.makedirs(qr_dir, exist_ok=True)

    filename = f"qr-item-{item.id}.png"
    filepath = os.path.join(qr_dir, filename)

    # Encode item verification URL without exposing private details
    clean_base = base_url.rstrip("/") if base_url else ""
    payload = f"{clean_base}/items/qr/{item.qr_code}" if clean_base else f"/items/qr/{item.qr_code}"

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="white").convert("RGB")
    img.save(filepath, format="PNG")

    item.qr_image_url = f"/uploads/qrcodes/{filename}"
    return filepath


def resolve_qr_identifier(raw_code: str):
    """Validate a QR identifier (SLF-<id>-<token>, URL, ITEM#<id>, or numeric ID) and return Item or None."""
    from app.models import Item

    if not raw_code:
        return None
    cleaned = raw_code.strip()

    # Extract token if full URL was pasted
    if "/items/qr/" in cleaned:
        cleaned = cleaned.split("/items/qr/")[-1].strip().split("?")[0].split("/")[0]
    elif "/items/" in cleaned:
        tail = cleaned.split("/items/")[-1].strip().split("?")[0].split("/")[0]
        if tail.isdigit():
            return Item.query.get(int(tail))

    if cleaned.upper().startswith("SLF-"):
        return Item.query.filter_by(qr_code=cleaned.upper()).first()

    if cleaned.upper().startswith("LOSTFOUND-ITEM-"):
        parts = cleaned.split("|")[0].split("-")
        if parts[-1].isdigit():
            return Item.query.get(int(parts[-1]))

    if cleaned.upper().startswith("ITEM#"):
        num = cleaned[5:].strip()
        if num.isdigit():
            return Item.query.get(int(num))

    if cleaned.isdigit():
        return Item.query.get(int(cleaned))

    return None
