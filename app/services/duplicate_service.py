from app.extensions import db
from app.models import DuplicateFlag, Item
from app.services.matching_service import extract_color_tokens, extract_keywords
from app.utils.constants import DUPLICATE_THRESHOLD


def compute_duplicate_score(candidate: Item, existing: Item) -> tuple[int, str]:
    """Compare same-category, same-type reports for potential duplication (0-100)."""
    cat_a = (candidate.category or "").strip().lower()
    cat_b = (existing.category or "").strip().lower()
    if not cat_a or cat_a != cat_b:
        return 0, ""

    score = 25  # Same category & same report type
    reasons = [f"Same category ({existing.category}) & report type ({existing.report_type})"]

    title_a = (candidate.title or "").strip().lower()
    title_b = (existing.title or "").strip().lower()
    if title_a and title_b:
        if title_a == title_b:
            score += 35
            reasons.append("Identical title")
        elif title_a in title_b or title_b in title_a:
            score += 25
            reasons.append("Very similar title")
        else:
            kw_a = extract_keywords(title_a)
            kw_b = extract_keywords(title_b)
            if kw_a and kw_b:
                overlap = len(kw_a & kw_b) / max(1, len(kw_a | kw_b))
                pts = min(30, round(overlap * 35))
                if pts > 0:
                    score += pts
                    reasons.append(f"Title keyword overlap ({pts} pts)")

    # Brand (15 pts)
    brand_a = (candidate.brand or "").strip().lower()
    brand_b = (existing.brand or "").strip().lower()
    if brand_a and brand_b and brand_a == brand_b:
        score += 15
        reasons.append(f"Same brand ({existing.brand})")

    # Color (15 pts)
    color_a = (candidate.color or "").strip().lower()
    color_b = (existing.color or "").strip().lower()
    if color_a and color_b:
        if color_a == color_b or (extract_color_tokens(color_a) & extract_color_tokens(color_b)):
            score += 15
            reasons.append(f"Matching colour ({existing.color})")

    # Location / description bonus (10 pts)
    loc_a = (candidate.location_name or "").strip().lower()
    loc_b = (existing.location_name or "").strip().lower()
    if loc_a and loc_b and (loc_a == loc_b or loc_a in loc_b or loc_b in loc_a):
        score += 10
        reasons.append(f"Same location ({existing.location_name})")
    else:
        desc_a = extract_keywords(candidate.description)
        desc_b = extract_keywords(existing.description)
        if desc_a and desc_b and len(desc_a & desc_b) >= 2:
            score += 10
            reasons.append("Similar description details")

    final_score = min(100, score)
    return final_score, "; ".join(reasons)


def check_for_duplicate(candidate: Item) -> dict:
    """Flag possible duplicates when similarity score is >= 75."""
    if not candidate or not candidate.category or not candidate.report_type:
        return {"isDuplicate": False, "score": 0, "duplicateOfId": None, "reason": ""}

    existing_items = Item.query.filter(
        Item.report_type == candidate.report_type.upper(),
        Item.category == candidate.category,
        Item.status != "CLOSED",
    ).all()

    best_match = None
    best_score = 0
    best_reason = ""

    for existing in existing_items:
        if candidate.id and existing.id == candidate.id:
            continue
        score, reason = compute_duplicate_score(candidate, existing)
        if score >= DUPLICATE_THRESHOLD and score > best_score:
            best_score = score
            best_match = existing
            best_reason = reason

    if best_match:
        return {
            "isDuplicate": True,
            "score": best_score,
            "duplicateOfId": best_match.id,
            "duplicateTitle": best_match.title,
            "reason": f"Possible duplicate of #{best_match.id} '{best_match.title}' ({best_score}% similarity: {best_reason}).",
        }

    return {"isDuplicate": False, "score": 0, "duplicateOfId": None, "reason": ""}


def record_duplicate_flag(item: Item, dup_result: dict) -> DuplicateFlag | None:
    if not dup_result or not dup_result.get("isDuplicate"):
        return None
    item.is_duplicate = True
    item.duplicate_of_id = dup_result.get("duplicateOfId")
    flag = DuplicateFlag(
        item_id=item.id,
        suspected_duplicate_of_id=dup_result.get("duplicateOfId"),
        similarity_score=dup_result.get("score", DUPLICATE_THRESHOLD),
        reason=dup_result.get("reason", "Potential duplicate detected"),
        status="PENDING_REVIEW",
    )
    db.session.add(flag)
    return flag
