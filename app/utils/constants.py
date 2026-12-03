CATEGORIES = [
    "Electronics",
    "Bags & Wallets",
    "Documents & IDs",
    "Keys",
    "Clothing & Apparel",
    "Jewelry & Watches",
    "Books & Stationery",
    "Pets & Animals",
    "Other",
]

REPORT_TYPES = ("LOST", "FOUND")

ITEM_STATUSES = (
    "OPEN",
    "MATCHED",
    "CLAIM_PENDING",
    "CLAIMED",
    "RETURNED",
    "CLOSED",
)

# Server-enforced item status state machine:
# OPEN -> MATCHED -> CLAIM_PENDING -> CLAIMED -> RETURNED -> CLOSED
ALLOWED_STATUS_TRANSITIONS = {
    "OPEN": {"MATCHED", "CLAIM_PENDING", "CLOSED"},
    "MATCHED": {"OPEN", "CLAIM_PENDING", "CLOSED"},
    "CLAIM_PENDING": {"OPEN", "MATCHED", "CLAIMED", "CLOSED"},
    "CLAIMED": {"RETURNED", "CLOSED"},
    "RETURNED": {"CLOSED"},
    "CLOSED": set(),
}

CLAIM_STATUSES = ("PENDING", "APPROVED", "REJECTED")

DUPLICATE_FLAG_STATUSES = ("PENDING_REVIEW", "CONFIRMED_DUPLICATE", "DISMISSED")

MATCH_HIGH_THRESHOLD = 70
MATCH_MEDIUM_THRESHOLD = 45
MATCH_WEAK_THRESHOLD = 20
DUPLICATE_THRESHOLD = 75
