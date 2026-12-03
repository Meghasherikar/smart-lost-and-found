import os
from datetime import datetime
from decimal import Decimal, InvalidOperation
from flask import Blueprint, jsonify, request, send_file
from flask_login import current_user
from sqlalchemy import or_
from app.extensions import db
from app.models import Item, ItemStatusHistory
from app.services.duplicate_service import check_for_duplicate, record_duplicate_flag
from app.services.matching_service import (
    find_matches_for_item,
    recalculate_and_notify_matches,
)
from app.services.qr_service import ensure_item_qr, resolve_qr_identifier
from app.services.status_service import (
    log_activity,
    record_status_change,
    validate_status_transition,
)
from app.utils.constants import ALLOWED_STATUS_TRANSITIONS, CATEGORIES, REPORT_TYPES
from app.utils.files import save_uploaded_image
from app.utils.security import active_login_required

items_bp = Blueprint("items", __name__, url_prefix="/api/items")


def _parse_decimal(val):
    if val is None or str(val).strip() == "":
        return None
    try:
        return Decimal(str(val).strip())
    except (InvalidOperation, ValueError):
        return None


def _parse_datetime(val):
    if not val:
        return datetime.utcnow()
    raw = str(val).strip().replace("Z", "")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return datetime.utcnow()


def _can_view_private(item: Item) -> bool:
    if not current_user.is_authenticated:
        return False
    return current_user.is_admin or item.user_id == current_user.id


@items_bp.get("")
def list_items():
    q = (request.args.get("q") or "").strip()
    category = (request.args.get("category") or "").strip()
    report_type = (request.args.get("reportType") or "").strip().upper()
    status = (request.args.get("status") or "").strip().upper()
    date_from = (request.args.get("dateFrom") or "").strip()
    date_to = (request.args.get("dateTo") or "").strip()

    query = Item.query

    if q:
        pattern = f"%{q}%"
        query = query.filter(
            or_(
                Item.title.ilike(pattern),
                Item.description.ilike(pattern),
                Item.brand.ilike(pattern),
                Item.color.ilike(pattern),
                Item.location_name.ilike(pattern),
            )
        )
    if category and category.upper() != "ALL":
        query = query.filter(Item.category == category)
    if report_type in REPORT_TYPES:
        query = query.filter(Item.report_type == report_type)
    if status and status != "ALL":
        query = query.filter(Item.status == status)
    if date_from:
        try:
            dt_from = datetime.strptime(date_from, "%Y-%m-%d")
            query = query.filter(Item.date_reported >= dt_from)
        except ValueError:
            pass
    if date_to:
        try:
            dt_to = datetime.strptime(date_to, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            query = query.filter(Item.date_reported <= dt_to)
        except ValueError:
            pass

    items = query.order_by(Item.created_at.desc()).all()
    return jsonify([it.to_dict(include_private=False) for it in items])


@items_bp.get("/map")
def map_items():
    report_type = (request.args.get("reportType") or "").strip().upper()
    query = Item.query.filter(Item.latitude.isnot(None), Item.longitude.isnot(None))
    if report_type in REPORT_TYPES:
        query = query.filter(Item.report_type == report_type)
    items = query.order_by(Item.created_at.desc()).all()
    return jsonify(
        [
            {
                "id": it.id,
                "title": it.title,
                "reportType": it.report_type,
                "category": it.category,
                "status": it.status,
                "locationName": it.location_name or "Campus Location",
                "latitude": float(it.latitude),
                "longitude": float(it.longitude),
                "dateReported": it.date_reported.isoformat() if it.date_reported else None,
                "imageUrl": it.image_url,
            }
            for it in items
        ]
    )


@items_bp.get("/matches/all")
def all_smart_matches():
    """Return weighted smart matching pairs across active LOST and FOUND reports."""
    scope = (request.args.get("scope") or "all").lower()
    lost_query = Item.query.filter(
        Item.report_type == "LOST",
        Item.status.in_(["OPEN", "MATCHED"]),
    )
    if scope == "mine" and current_user.is_authenticated:
        lost_items = lost_query.filter(Item.user_id == current_user.id).order_by(Item.created_at.desc()).all()
    else:
        lost_items = lost_query.order_by(Item.created_at.desc()).limit(30).all()

    pairings = []
    seen_pairs = set()

    for lost in lost_items:
        matches = find_matches_for_item(lost)
        for m in matches:
            pair_key = (lost.id, m["item"]["id"])
            if pair_key not in seen_pairs:
                seen_pairs.add(pair_key)
                pairings.append(
                    {
                        "lostItem": lost.to_dict(include_private=False),
                        "foundItem": m["item"],
                        "score": m["score"],
                        "matchLevel": m["matchLevel"],
                        "matchReasons": m["matchReasons"],
                        "matchedAttributes": m["matchedAttributes"],
                        "unmatchedAttributes": m["unmatchedAttributes"],
                        "distanceKm": m["distanceKm"],
                        "breakdown": m["breakdown"],
                    }
                )

    if scope == "mine" and current_user.is_authenticated:
        my_found = (
            Item.query.filter(
                Item.report_type == "FOUND",
                Item.user_id == current_user.id,
                Item.status.in_(["OPEN", "MATCHED"]),
            )
            .order_by(Item.created_at.desc())
            .all()
        )
        for found in my_found:
            matches = find_matches_for_item(found)
            for m in matches:
                pair_key = (m["item"]["id"], found.id)
                if pair_key not in seen_pairs:
                    seen_pairs.add(pair_key)
                    pairings.append(
                        {
                            "lostItem": m["item"],
                            "foundItem": found.to_dict(include_private=False),
                            "score": m["score"],
                            "matchLevel": m["matchLevel"],
                            "matchReasons": m["matchReasons"],
                            "matchedAttributes": m["matchedAttributes"],
                            "unmatchedAttributes": m["unmatchedAttributes"],
                            "distanceKm": m["distanceKm"],
                            "breakdown": m["breakdown"],
                        }
                    )

    pairings.sort(key=lambda p: p["score"], reverse=True)
    return jsonify(pairings)


@items_bp.post("/check-duplicate")
@active_login_required
def precheck_duplicate():
    data = request.get_json(silent=True) or request.form
    candidate = Item(
        report_type=(data.get("reportType") or "").strip().upper(),
        title=(data.get("title") or "").strip(),
        category=(data.get("category") or "").strip(),
        brand=(data.get("brand") or "").strip(),
        color=(data.get("color") or "").strip(),
        description=(data.get("description") or "").strip(),
        location_name=(data.get("locationName") or "").strip(),
    )
    result = check_for_duplicate(candidate)
    return jsonify(result)


@items_bp.post("")
@active_login_required
def create_item():
    if request.content_type and "multipart/form-data" in request.content_type:
        data = request.form
        image_file = request.files.get("image") or request.files.get("file")
    else:
        data = request.get_json(silent=True) or {}
        image_file = None

    report_type = (data.get("reportType") or "").strip().upper()
    title = (data.get("title") or "").strip()
    category = (data.get("category") or "").strip()
    brand = (data.get("brand") or "").strip()
    color = (data.get("color") or "").strip()
    description = (data.get("description") or "").strip()
    location_name = (data.get("locationName") or "").strip()
    distinctive_features = (data.get("distinctiveFeatures") or "").strip()
    latitude = _parse_decimal(data.get("latitude"))
    longitude = _parse_decimal(data.get("longitude"))
    date_reported = _parse_datetime(data.get("dateReported"))

    if report_type not in REPORT_TYPES:
        return jsonify({"error": "Report type must be LOST or FOUND."}), 400
    if not title or len(title) < 3:
        return jsonify({"error": "Item title must be at least 3 characters."}), 400
    if not category:
        return jsonify({"error": "Category is required."}), 400
    if not location_name:
        return jsonify({"error": "Location is required."}), 400

    item = Item(
        user_id=current_user.id,
        report_type=report_type,
        title=title,
        category=category,
        brand=brand or None,
        color=color or None,
        description=description or None,
        location_name=location_name,
        latitude=latitude,
        longitude=longitude,
        date_reported=date_reported,
        status="OPEN",
        distinctive_features=distinctive_features or None,
    )

    if image_file and image_file.filename:
        try:
            item.image_url = save_uploaded_image(image_file, prefix=f"item-{report_type.lower()}")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    dup_result = check_for_duplicate(item)

    db.session.add(item)
    db.session.flush()

    if dup_result["isDuplicate"]:
        record_duplicate_flag(item, dup_result)

    ensure_item_qr(item, base_url=request.host_url.rstrip("/"))

    db.session.add(
        ItemStatusHistory(
            item_id=item.id,
            previous_status=None,
            new_status="OPEN",
            changed_by_user_id=current_user.id,
            changed_by_name=current_user.name,
            remarks=f"{report_type} report submitted" + (" (Potential duplicate flagged)" if item.is_duplicate else ""),
        )
    )
    log_activity(
        "ITEM_REPORTED",
        f"Reported {report_type} item #{item.id}: '{item.title}'"
        + (f" [Flagged duplicate of #{item.duplicate_of_id}]" if item.is_duplicate else ""),
        user=current_user,
        item_id=item.id,
    )

    matches = recalculate_and_notify_matches(item, actor_user=current_user)
    db.session.commit()

    return (
        jsonify(
            {
                "item": item.to_dict(include_private=True),
                "isDuplicate": dup_result["isDuplicate"],
                "duplicateWarning": dup_result.get("reason", ""),
                "duplicateScore": dup_result.get("score", 0),
                "matchCount": len(matches),
                "matches": matches[:5],
            }
        ),
        201,
    )


@items_bp.get("/<int:item_id>")
def get_item(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404

    include_priv = _can_view_private(item)
    payload = item.to_dict(include_private=include_priv)
    payload["allowedNextStatuses"] = sorted(ALLOWED_STATUS_TRANSITIONS.get(item.status, set()))
    payload["statusHistory"] = [h.to_dict() for h in item.status_history]
    payload["matches"] = find_matches_for_item(item)[:5]
    return jsonify(payload)


@items_bp.put("/<int:item_id>")
@active_login_required
def update_item(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404
    if not current_user.is_admin and item.user_id != current_user.id:
        return jsonify({"error": "Not authorized to update this item."}), 403

    data = request.get_json(silent=True) or request.form
    for field, attr in [
        ("title", "title"),
        ("category", "category"),
        ("brand", "brand"),
        ("color", "color"),
        ("description", "description"),
        ("locationName", "location_name"),
        ("distinctiveFeatures", "distinctive_features"),
    ]:
        if field in data and data.get(field) is not None:
            setattr(item, attr, str(data.get(field)).strip())

    if "latitude" in data:
        item.latitude = _parse_decimal(data.get("latitude"))
    if "longitude" in data:
        item.longitude = _parse_decimal(data.get("longitude"))
    if "dateReported" in data and data.get("dateReported"):
        item.date_reported = _parse_datetime(data.get("dateReported"))

    log_activity("ITEM_UPDATED", f"Updated item #{item.id}: '{item.title}'", user=current_user, item_id=item.id)
    matches = recalculate_and_notify_matches(item, actor_user=current_user)
    db.session.commit()

    return jsonify({"item": item.to_dict(include_private=True), "matchCount": len(matches)})


@items_bp.get("/<int:item_id>/matches")
def item_matches(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404
    return jsonify(find_matches_for_item(item))


@items_bp.get("/<int:item_id>/history")
def item_history(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404
    return jsonify([h.to_dict() for h in item.status_history])


@items_bp.route("/<int:item_id>/status", methods=["PUT", "PATCH", "POST"])
@active_login_required
def update_status(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404
    if not current_user.is_admin and item.user_id != current_user.id:
        return jsonify({"error": "Not authorized to update item status."}), 403

    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or request.args.get("status") or "").strip().upper()
    remarks = (data.get("remarks") or data.get("notes") or request.args.get("notes") or "").strip()

    ok, err = validate_status_transition(item.status, new_status)
    if not ok:
        return jsonify({"error": err}), 400

    record_status_change(
        item,
        new_status,
        changed_by_user=current_user,
        remarks=remarks,
        notify_owner=(current_user.id != item.user_id),
    )
    db.session.commit()
    return jsonify(item.to_dict(include_private=_can_view_private(item)))


@items_bp.post("/<int:item_id>/image")
@active_login_required
def upload_item_image(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404
    if not current_user.is_admin and item.user_id != current_user.id:
        return jsonify({"error": "Not authorized to upload image for this item."}), 403

    file_storage = request.files.get("file") or request.files.get("image")
    try:
        image_url = save_uploaded_image(file_storage, prefix=f"item-{item.id}")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    item.image_url = image_url
    log_activity("IMAGE_UPLOADED", f"Uploaded photo for item #{item.id}", user=current_user, item_id=item.id)
    db.session.commit()
    return jsonify({"message": "Image uploaded successfully.", "imageUrl": image_url})


@items_bp.get("/<int:item_id>/qr")
def get_item_qr(item_id: int):
    item = Item.query.get(item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404
    filepath = ensure_item_qr(item, base_url=request.host_url.rstrip("/"))
    db.session.commit()
    if not os.path.exists(filepath):
        return jsonify({"error": "QR file could not be generated."}), 500
    return send_file(filepath, mimetype="image/png", as_attachment=bool(request.args.get("download")))


@items_bp.get("/qr/lookup")
def lookup_qr():
    code = request.args.get("code") or ""
    item = resolve_qr_identifier(code)
    if not item:
        return jsonify({"error": "Invalid or unrecognized QR code identifier."}), 404
    return jsonify(
        {
            "itemId": item.id,
            "qrCode": item.qr_code,
            "title": item.title,
            "reportType": item.report_type,
            "status": item.status,
            "url": f"/items/{item.id}",
        }
    )


@items_bp.delete("/<int:item_id>")
@active_login_required
def delete_item(item_id: int):
    from app.models import ActivityLog, DuplicateFlag, Notification

    item = db.session.get(Item, item_id)
    if not item:
        return jsonify({"error": "Item not found."}), 404
    if not current_user.is_admin and item.user_id != current_user.id:
        return jsonify({"error": "Not authorized to delete this item."}), 403

    title = item.title
    # Clear nullable references safely across DB backends
    DuplicateFlag.query.filter_by(suspected_duplicate_of_id=item_id).update({"suspected_duplicate_of_id": None})
    Item.query.filter_by(duplicate_of_id=item_id).update({"duplicate_of_id": None})
    Notification.query.filter_by(item_id=item_id).update({"item_id": None})
    ActivityLog.query.filter_by(item_id=item_id).update({"item_id": None})

    log_activity("ITEM_DELETED", f"Deleted item #{item_id} ('{title}')", user=current_user, item_id=None)
    db.session.delete(item)
    db.session.commit()
    return jsonify({"message": "Item deleted successfully."})
