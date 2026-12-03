import math
import re
from app.models import Item, Notification
from app.services.status_service import create_notification, record_status_change
from app.utils.constants import (
    MATCH_HIGH_THRESHOLD,
    MATCH_MEDIUM_THRESHOLD,
    MATCH_WEAK_THRESHOLD,
)

STOP_WORDS = {
    "a", "an", "the", "and", "or", "in", "on", "at", "to", "for",
    "of", "with", "is", "was", "were", "near", "by", "my", "lost", "found",
    "has", "have", "had", "it", "this", "that", "from", "inside", "item",
}


def extract_keywords(text: str | None) -> set[str]:
    if not text:
        return set()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return {tok for tok in cleaned.split() if len(tok) > 2 and tok not in STOP_WORDS}


def extract_color_tokens(color: str | None) -> set[str]:
    if not color:
        return set()
    cleaned = re.sub(r"[^a-z0-9\s]", " ", color.lower())
    ignored = {"case", "shade", "dark", "light", "matte", "glossy", "color", "colour"}
    return {tok for tok in cleaned.split() if len(tok) >= 3 and tok not in ignored}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_radius_km * c


def compute_weighted_match(item_a: Item, item_b: Item) -> dict:
    """Weighted, rule-based smart matching engine (max 100 points).

    Weights:
      1. Category similarity: 30 pts
      2. Title, description and feature-word similarity: 25 pts
      3. Brand similarity: 15 pts
      4. Colour similarity: 15 pts
      5. Distance using Haversine formula: 10 pts
      6. Report date proximity: 5 pts
    """
    reasons: list[str] = []
    matched_attrs: list[str] = []
    unmatched_attrs: list[str] = []

    # 1. Category similarity (30 points)
    cat_a = (item_a.category or "").strip().lower()
    cat_b = (item_b.category or "").strip().lower()
    cat_score = 0
    if cat_a and cat_b:
        if cat_a == cat_b:
            cat_score = 30
            reasons.append(f"Exact category match: {item_a.category} (30/30)")
            matched_attrs.append(f"Category: {item_a.category}")
        elif cat_a in cat_b or cat_b in cat_a or (set(cat_a.split()) & set(cat_b.split())):
            cat_score = 18
            reasons.append(f"Related category: {item_b.category} (18/30)")
            matched_attrs.append(f"Category (partial): {item_b.category}")
        else:
            unmatched_attrs.append(f"Category ({item_a.category} vs {item_b.category})")
    else:
        unmatched_attrs.append("Category missing")

    # 2. Title, description & feature-word similarity (25 points)
    text_a = f"{item_a.title or ''} {item_a.description or ''} {item_a.distinctive_features or ''}"
    text_b = f"{item_b.title or ''} {item_b.description or ''} {item_b.distinctive_features or ''}"
    words_a = extract_keywords(text_a)
    words_b = extract_keywords(text_b)
    shared_words = sorted(words_a & words_b)
    text_score = 0
    if shared_words:
        union_len = max(1, len(words_a | words_b))
        jaccard = len(shared_words) / union_len
        text_score = min(25, round(jaccard * 35 + min(15, len(shared_words) * 4)))
        preview = ", ".join(shared_words[:5])
        reasons.append(f"Shared keywords: {preview} ({text_score}/25)")
        matched_attrs.append(f"Keywords ({len(shared_words)}): {preview}")
    else:
        unmatched_attrs.append("No shared title/description keywords")

    # 3. Brand similarity (15 points)
    brand_a = (item_a.brand or "").strip().lower()
    brand_b = (item_b.brand or "").strip().lower()
    brand_score = 0
    if brand_a and brand_b:
        if brand_a == brand_b:
            brand_score = 15
            reasons.append(f"Brand match: {item_a.brand} (15/15)")
            matched_attrs.append(f"Brand: {item_a.brand}")
        elif brand_a in brand_b or brand_b in brand_a:
            brand_score = 8
            reasons.append(f"Partial brand match: {item_b.brand} (8/15)")
            matched_attrs.append(f"Brand (partial): {item_b.brand}")
        else:
            unmatched_attrs.append(f"Brand ({item_a.brand} vs {item_b.brand})")
    else:
        unmatched_attrs.append("Brand not specified on one or both reports")

    # 4. Colour similarity (15 points)
    color_a = (item_a.color or "").strip().lower()
    color_b = (item_b.color or "").strip().lower()
    color_score = 0
    if color_a and color_b:
        if color_a == color_b:
            color_score = 15
            reasons.append(f"Colour match: {item_a.color} (15/15)")
            matched_attrs.append(f"Colour: {item_a.color}")
        else:
            tok_a = extract_color_tokens(color_a)
            tok_b = extract_color_tokens(color_b)
            shared_colors = sorted(tok_a & tok_b)
            if shared_colors:
                ratio = len(shared_colors) / max(1, len(tok_a | tok_b))
                color_score = max(10, min(15, round(15 * ratio) + 3))
                reasons.append(f"Colour overlap ({', '.join(shared_colors)}) ({color_score}/15)")
                matched_attrs.append(f"Colour overlap: {', '.join(shared_colors)}")
            else:
                unmatched_attrs.append(f"Colour ({item_a.color} vs {item_b.color})")
    else:
        unmatched_attrs.append("Colour not specified on one or both reports")

    # 5. Distance using Haversine formula (10 points)
    dist_score = 0
    distance_km = None
    if (
        item_a.latitude is not None
        and item_a.longitude is not None
        and item_b.latitude is not None
        and item_b.longitude is not None
    ):
        distance_km = round(
            haversine_km(
                float(item_a.latitude),
                float(item_a.longitude),
                float(item_b.latitude),
                float(item_b.longitude),
            ),
            2,
        )
        if distance_km <= 0.5:
            dist_score = 10
        elif distance_km <= 1.0:
            dist_score = 9
        elif distance_km <= 3.0:
            dist_score = 7
        elif distance_km <= 5.0:
            dist_score = 5
        elif distance_km <= 15.0:
            dist_score = 2

        if dist_score > 0:
            reasons.append(f"Location proximity: {distance_km} km apart ({dist_score}/10)")
            matched_attrs.append(f"Distance: {distance_km} km")
        else:
            unmatched_attrs.append(f"Distance too far ({distance_km} km)")
    else:
        unmatched_attrs.append("GPS coordinates missing on one or both reports")

    # 6. Report date proximity (5 points)
    date_score = 0
    if item_a.date_reported and item_b.date_reported:
        days_diff = abs((item_a.date_reported.date() - item_b.date_reported.date()).days)
        if days_diff <= 1:
            date_score = 5
        elif days_diff <= 3:
            date_score = 4
        elif days_diff <= 7:
            date_score = 3
        elif days_diff <= 14:
            date_score = 1

        if date_score > 0:
            reasons.append(f"Reported within {days_diff} day(s) ({date_score}/5)")
            matched_attrs.append(f"Date proximity: {days_diff} day(s)")
        else:
            unmatched_attrs.append(f"Reported {days_diff} days apart")
    else:
        unmatched_attrs.append("Report date missing")

    total_score = min(100, cat_score + text_score + brand_score + color_score + dist_score + date_score)

    if total_score >= MATCH_HIGH_THRESHOLD:
        level = "HIGH"
    elif total_score >= MATCH_MEDIUM_THRESHOLD:
        level = "MEDIUM"
    elif total_score >= MATCH_WEAK_THRESHOLD:
        level = "WEAK"
    else:
        level = "NONE"

    return {
        "score": total_score,
        "matchLevel": level,
        "reasons": reasons,
        "matchedAttributes": matched_attrs,
        "unmatchedAttributes": unmatched_attrs,
        "distanceKm": distance_km,
        "breakdown": {
            "category": cat_score,
            "text": text_score,
            "brand": brand_score,
            "color": color_score,
            "distance": dist_score,
            "date": date_score,
        },
    }


def find_matches_for_item(item: Item) -> list[dict]:
    """Compare LOST reports against FOUND reports (or vice versa), excluding self."""
    if not item or not item.report_type:
        return []

    target_type = "FOUND" if item.report_type.upper() == "LOST" else "LOST"
    candidates = (
        Item.query.filter(
            Item.report_type == target_type,
            Item.id != item.id,
            Item.status.in_(["OPEN", "MATCHED"]),
        )
        .order_by(Item.created_at.desc())
        .all()
    )

    results = []
    for candidate in candidates:
        eval_res = compute_weighted_match(item, candidate)
        if eval_res["score"] >= MATCH_WEAK_THRESHOLD:
            results.append(
                {
                    "item": candidate.to_dict(include_private=False),
                    "score": eval_res["score"],
                    "matchLevel": eval_res["matchLevel"],
                    "matchReasons": eval_res["reasons"],
                    "matchedAttributes": eval_res["matchedAttributes"],
                    "unmatchedAttributes": eval_res["unmatchedAttributes"],
                    "distanceKm": eval_res["distanceKm"],
                    "breakdown": eval_res["breakdown"],
                }
            )

    results.sort(key=lambda r: r["score"], reverse=True)
    return results


def recalculate_and_notify_matches(item: Item, actor_user=None) -> list[dict]:
    """Recalculate matches after item creation/update and send HIGH match notifications."""
    if item.status not in ("OPEN", "MATCHED"):
        return []

    matches = find_matches_for_item(item)
    high_matches = [m for m in matches if m["score"] >= MATCH_HIGH_THRESHOLD]

    if high_matches and item.status == "OPEN":
        record_status_change(
            item,
            "MATCHED",
            changed_by_user=actor_user,
            changed_by_name="Smart Matching Engine",
            remarks=f"Detected {len(high_matches)} high-confidence match(es) (top score: {high_matches[0]['score']}%).",
            notify_owner=False,
        )

    for m in high_matches:
        cand_id = m["item"]["id"]
        candidate = Item.query.get(cand_id)
        if not candidate:
            continue

        if candidate.status == "OPEN":
            record_status_change(
                candidate,
                "MATCHED",
                changed_by_user=actor_user,
                changed_by_name="Smart Matching Engine",
                remarks=f"High-confidence match ({m['score']}%) found with {item.report_type} item #{item.id}.",
                notify_owner=False,
            )

        # Notify owner of the item (avoid duplicate notifications for same pair)
        if item.user_id and item.user_id != candidate.user_id:
            _notify_if_new(
                user_id=item.user_id,
                item_id=item.id,
                title=f"High Match Found ({m['score']}%) for '{item.title}'",
                message=(
                    f"Your {item.report_type} report '{item.title}' matched {candidate.report_type} "
                    f"item #{candidate.id} ('{candidate.title}') with a {m['score']}% HIGH confidence score."
                ),
            )
            _notify_if_new(
                user_id=candidate.user_id,
                item_id=candidate.id,
                title=f"High Match Found ({m['score']}%) for '{candidate.title}'",
                message=(
                    f"Your {candidate.report_type} report '{candidate.title}' matched {item.report_type} "
                    f"item #{item.id} ('{item.title}') with a {m['score']}% HIGH confidence score."
                ),
            )

    return matches


def _notify_if_new(user_id: int, item_id: int, title: str, message: str):
    existing = Notification.query.filter_by(
        user_id=user_id,
        item_id=item_id,
        event_type="HIGH_MATCH",
        title=title[:150],
    ).first()
    if not existing:
        create_notification(
            user_id=user_id,
            item_id=item_id,
            event_type="HIGH_MATCH",
            title=title,
            message=message,
        )
