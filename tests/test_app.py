import io
import os
import tempfile
from datetime import datetime, timedelta
from PIL import Image
import pytest

from config import TestConfig
from app import create_app
from app.extensions import bcrypt, db
from app.models import Claim, DuplicateFlag, Item, ItemStatusHistory, Notification, User
from app.services.matching_service import compute_weighted_match, haversine_km


@pytest.fixture()
def app():
    tmp_uploads = tempfile.mkdtemp(prefix="slf_test_uploads_")

    class LocalTestConfig(TestConfig):
        UPLOAD_FOLDER = tmp_uploads
        QR_FOLDER = os.path.join(tmp_uploads, "qrcodes")

    flask_app = create_app(LocalTestConfig, init_db=True, seed_data=False)

    with flask_app.app_context():
        admin = User(
            name="Admin User",
            email="admin@test.local",
            password_hash=bcrypt.generate_password_hash("Admin123!").decode("utf-8"),
            role="ADMIN",
            enabled=True,
        )
        alice = User(
            name="Alice Student",
            email="alice@test.local",
            password_hash=bcrypt.generate_password_hash("Pass123!").decode("utf-8"),
            role="USER",
            enabled=True,
        )
        bob = User(
            name="Bob Finder",
            email="bob@test.local",
            password_hash=bcrypt.generate_password_hash("Pass123!").decode("utf-8"),
            role="USER",
            enabled=True,
        )
        db.session.add_all([admin, alice, bob])
        db.session.commit()

    yield flask_app


@pytest.fixture()
def client(app):
    return app.test_client()


def make_test_png() -> io.BytesIO:
    buf = io.BytesIO()
    img = Image.new("RGB", (40, 40), color=(79, 70, 229))
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def login_as(client, email, password):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_registration_login_logout_and_role_protection(client):
    # Register new user
    r = client.post(
        "/api/auth/register",
        json={"name": "Charlie", "email": "charlie@campus.edu", "password": "secret123", "phone": "99999"},
    )
    assert r.status_code == 201

    # Duplicate email blocked
    r_dup = client.post(
        "/api/auth/register",
        json={"name": "Charlie 2", "email": "charlie@campus.edu", "password": "secret123"},
    )
    assert r_dup.status_code == 409

    # Login
    r_login = login_as(client, "charlie@campus.edu", "secret123")
    assert r_login.status_code == 200
    assert r_login.get_json()["role"] == "USER"

    # Regular user cannot access admin endpoints
    assert client.get("/api/admin/analytics").status_code == 403
    assert client.get("/admin").status_code == 302

    # Logout
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").get_json()["authenticated"] is False


def test_reporting_images_qr_search_and_privacy(client, app):
    login_as(client, "alice@test.local", "Pass123!")

    # Submit LOST report with image upload
    resp = client.post(
        "/api/items",
        data={
            "reportType": "LOST",
            "title": "Apple iPhone 14 Pro in Blue Case",
            "category": "Electronics",
            "brand": "Apple",
            "color": "Blue",
            "locationName": "Central Library 2nd Floor",
            "latitude": "28.6139",
            "longitude": "77.2090",
            "dateReported": datetime.utcnow().strftime("%Y-%m-%dT%H:%M"),
            "description": "Lost near study desk",
            "distinctiveFeatures": "Secret cat sticker and passcode 7890",
            "image": (make_test_png(), "iphone.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    payload = resp.get_json()
    item_id = payload["item"]["id"]
    qr_code = payload["item"]["qrCode"]
    assert payload["item"]["imageUrl"].startswith("/uploads/")
    assert qr_code.startswith(f"SLF-{item_id}-")

    # QR endpoint returns valid PNG
    qr_resp = client.get(f"/api/items/{item_id}/qr")
    assert qr_resp.status_code == 200
    assert qr_resp.mimetype == "image/png"

    # QR lookup works
    qr_lookup = client.get(f"/api/items/qr/lookup?code={qr_code}")
    assert qr_lookup.status_code == 200
    assert qr_lookup.get_json()["itemId"] == item_id

    # QR landing route redirects to item page
    qr_landing = client.get(f"/items/qr/{qr_code}")
    assert qr_landing.status_code == 302
    assert f"/items/{item_id}" in qr_landing.location

    # Public viewer (Bob) cannot see private distinctiveFeatures or email
    client.post("/api/auth/logout")
    login_as(client, "bob@test.local", "Pass123!")
    detail = client.get(f"/api/items/{item_id}").get_json()
    assert "distinctiveFeatures" not in detail
    assert "reporterEmail" not in detail

    # Search and filters
    s1 = client.get("/api/items?q=iPhone&category=Electronics&reportType=LOST").get_json()
    assert len(s1) == 1
    s2 = client.get("/api/items?reportType=FOUND").get_json()
    assert len(s2) == 0

    # Map endpoint returns coordinates
    m = client.get("/api/items/map").get_json()
    assert len(m) == 1
    assert m[0]["reportType"] == "LOST"


def test_weighted_matching_engine_and_notifications(client, app):
    # Verify exact math weights and thresholds
    with app.app_context():
        now = datetime.utcnow()
        a = Item(
            user_id=2,
            report_type="LOST",
            title="Apple iPhone 14 Blue Case",
            category="Electronics",
            brand="Apple",
            color="Blue",
            description="Cat sticker on back",
            distinctive_features="Cracked screen protector",
            latitude=28.6139,
            longitude=77.2090,
            date_reported=now,
        )
        b = Item(
            user_id=3,
            report_type="FOUND",
            title="Apple iPhone 14 Blue Case",
            category="Electronics",
            brand="Apple",
            color="Blue",
            description="Cat sticker on back",
            distinctive_features="Cracked screen protector",
            latitude=28.6140,
            longitude=77.2091,
            date_reported=now,
        )
        res = compute_weighted_match(a, b)
        assert res["score"] == 100
        assert res["matchLevel"] == "HIGH"
        assert res["breakdown"] == {
            "category": 30,
            "text": 25,
            "brand": 15,
            "color": 15,
            "distance": 10,
            "date": 5,
        }
        assert haversine_km(28.6139, 77.2090, 28.6139, 77.2090) == 0.0

    # End-to-end API matching: Alice reports LOST, Bob reports matching FOUND
    login_as(client, "alice@test.local", "Pass123!")
    r_lost = client.post(
        "/api/items",
        json={
            "reportType": "LOST",
            "title": "Dell XPS 15 Laptop Grey Sleeve",
            "category": "Electronics",
            "brand": "Dell",
            "color": "Grey",
            "locationName": "CS Lab 3",
            "latitude": 28.6150,
            "longitude": 77.2100,
            "description": "Ubuntu dual boot sticker on cover",
            "distinctiveFeatures": "Scratch near Dell logo",
        },
    )
    lost_id = r_lost.get_json()["item"]["id"]

    # Also another LOST item in same category should NOT match LOST vs LOST
    r_lost2 = client.post(
        "/api/items",
        json={
            "reportType": "LOST",
            "title": "Dell Inspiron Laptop",
            "category": "Electronics",
            "brand": "Dell",
            "color": "Silver",
            "locationName": "Hostel",
        },
    )
    lost2_id = r_lost2.get_json()["item"]["id"]
    assert client.get(f"/api/items/{lost_id}/matches").get_json() == []

    # Bob submits matching FOUND item -> HIGH match + notification for Alice & Bob
    client.post("/api/auth/logout")
    login_as(client, "bob@test.local", "Pass123!")
    r_found = client.post(
        "/api/items",
        json={
            "reportType": "FOUND",
            "title": "Found Dell XPS 15 Laptop in Grey Sleeve",
            "category": "Electronics",
            "brand": "Dell",
            "color": "Grey",
            "locationName": "CS Lab 3",
            "latitude": 28.6151,
            "longitude": 77.2101,
            "description": "Has Ubuntu sticker on cover",
            "distinctiveFeatures": "Small scratch on Dell logo",
        },
    )
    found_id = r_found.get_json()["item"]["id"]
    matches = client.get(f"/api/items/{lost_id}/matches").get_json()
    assert len(matches) == 1
    assert matches[0]["item"]["id"] == found_id
    assert matches[0]["score"] >= 70
    assert matches[0]["matchLevel"] == "HIGH"
    assert len(matches[0]["matchedAttributes"]) >= 1
    assert isinstance(matches[0]["unmatchedAttributes"], list)
    assert all(m["item"]["id"] != lost2_id for m in matches)

    # Alice receives HIGH match notification
    client.post("/api/auth/logout")
    login_as(client, "alice@test.local", "Pass123!")
    assert client.get("/api/notifications/unread-count").get_json()["count"] >= 1
    notifs = client.get("/api/notifications").get_json()
    assert any(n["eventType"] == "HIGH_MATCH" for n in notifs)
    assert client.post("/api/notifications/read-all").status_code == 200
    assert client.get("/api/notifications/unread-count").get_json()["count"] == 0


def test_duplicate_detection_flagging_and_admin_resolution(client):
    login_as(client, "alice@test.local", "Pass123!")
    payload = {
        "reportType": "LOST",
        "title": "Brown Leather Fossil Wallet",
        "category": "Bags & Wallets",
        "brand": "Fossil",
        "color": "Brown",
        "locationName": "Student Cafeteria",
        "description": "Lost during lunch break",
    }
    assert client.post("/api/items", json=payload).status_code == 201

    # Pre-check detects duplicate >= 75
    dup_check = client.post("/api/items/check-duplicate", json=payload).get_json()
    assert dup_check["isDuplicate"] is True
    assert dup_check["score"] >= 75

    # User submits anyway -> allowed, and DuplicateFlag recorded for admin
    r2 = client.post("/api/items", json=payload)
    assert r2.status_code == 201
    assert r2.get_json()["isDuplicate"] is True

    client.post("/api/auth/logout")
    login_as(client, "admin@test.local", "Admin123!")
    flags = client.get("/api/admin/duplicates").get_json()
    assert len(flags) == 1
    assert flags[0]["similarityScore"] >= 75

    # Dismiss duplicate flag
    res = client.post(f"/api/admin/duplicates/{flags[0]['id']}/resolve", json={"status": "DISMISSED"})
    assert res.status_code == 200
    assert res.get_json()["status"] == "DISMISSED"


def test_claim_workflow_status_transitions_and_admin_controls(client):
    # Bob reports FOUND item
    login_as(client, "bob@test.local", "Pass123!")
    r_item = client.post(
        "/api/items",
        json={
            "reportType": "FOUND",
            "title": "Honda Keys with Blue Carabiner",
            "category": "Keys",
            "brand": "Honda",
            "color": "Blue",
            "locationName": "Gate B",
            "distinctiveFeatures": "Locker tag #42",
        },
    )
    item_id = r_item.get_json()["item"]["id"]

    # Bob cannot claim his own item
    r_self = client.post(f"/api/claims/{item_id}", json={"verificationAnswer": "Locker tag 42"})
    assert r_self.status_code == 400

    # Invalid direct status transition OPEN -> CLAIMED is rejected by server
    r_bad_status = client.put(f"/api/items/{item_id}/status", json={"status": "CLAIMED"})
    assert r_bad_status.status_code == 400

    # Alice submits ownership claim with proof photo
    client.post("/api/auth/logout")
    login_as(client, "alice@test.local", "Pass123!")
    r_claim = client.post(
        f"/api/claims/{item_id}",
        data={
            "verificationAnswer": "Has locker tag #42 on blue carabiner",
            "message": "Dropped near gate B",
            "proofImage": (make_test_png(), "proof.png"),
        },
        content_type="multipart/form-data",
    )
    assert r_claim.status_code == 201
    claim_id = r_claim.get_json()["claimId"]

    # Item moved to CLAIM_PENDING
    assert client.get(f"/api/items/{item_id}").get_json()["status"] == "CLAIM_PENDING"

    # Admin approves claim -> item moves to CLAIMED, then RETURNED, then CLOSED
    client.post("/api/auth/logout")
    login_as(client, "admin@test.local", "Admin123!")
    r_app = client.post(
        f"/api/claims/{claim_id}/review",
        json={"status": "APPROVED", "reviewNotes": "Tag #42 verified"},
    )
    assert r_app.status_code == 200
    assert r_app.get_json()["itemStatus"] == "CLAIMED"

    assert client.put(f"/api/items/{item_id}/status", json={"status": "RETURNED", "remarks": "Handed over"}).status_code == 200
    assert client.put(f"/api/items/{item_id}/status", json={"status": "CLOSED", "remarks": "Case closed"}).status_code == 200

    # Terminal CLOSED -> OPEN must fail
    assert client.put(f"/api/items/{item_id}/status", json={"status": "OPEN"}).status_code == 400

    # Complete status history recorded
    history = client.get(f"/api/items/{item_id}/history").get_json()
    statuses = [h["newStatus"] for h in history]
    assert "OPEN" in statuses
    assert "CLAIM_PENDING" in statuses
    assert "CLAIMED" in statuses
    assert "RETURNED" in statuses
    assert "CLOSED" in statuses

    # Admin analytics reflects real DB counts
    ana = client.get("/api/admin/analytics").get_json()
    assert ana["totalUsers"] == 3
    assert ana["totalItems"] == 1
    assert ana["resolvedItems"] == 1
    assert ana["recoveryRate"] == 100.0
    assert "Keys" in ana["categoryDistribution"]
    assert len(ana["monthlyReports"]) >= 1

    # Admin toggle user status disables Alice from logging in
    users = client.get("/api/admin/users").get_json()
    alice_row = next(u for u in users if u["email"] == "alice@test.local")
    assert client.post(f"/api/admin/users/{alice_row['id']}/toggle-status").status_code == 200
    client.post("/api/auth/logout")
    assert login_as(client, "alice@test.local", "Pass123!").status_code == 403


def test_all_html_pages_render_cleanly(client):
    for route in ["/", "/dashboard", "/browse", "/matches", "/map", "/login", "/register"]:
        resp = client.get(route)
        assert resp.status_code == 200

    login_as(client, "admin@test.local", "Admin123!")
    for route in ["/report/lost", "/report/found", "/my-reports", "/notifications", "/profile", "/admin"]:
        resp = client.get(route)
        assert resp.status_code == 200


def test_profile_edit_item_update_delete_and_admin_notifications(client, app):
    # Profile update & password change
    login_as(client, "alice@test.local", "Pass123!")
    r_prof = client.put(
        "/api/auth/profile",
        json={
            "name": "Alice Updated",
            "phone": "+91 90000 00001",
            "currentPassword": "Pass123!",
            "newPassword": "NewPass123!",
        },
    )
    assert r_prof.status_code == 200
    client.post("/api/auth/logout")
    assert login_as(client, "alice@test.local", "NewPass123!").status_code == 200

    # Create item, update it to match FOUND item -> recalculates matches
    r_lost = client.post(
        "/api/items",
        json={
            "reportType": "LOST",
            "title": "Blue Watch",
            "category": "Jewelry & Watches",
            "locationName": "Gym",
        },
    )
    lost_id = r_lost.get_json()["item"]["id"]

    client.post("/api/auth/logout")
    login_as(client, "bob@test.local", "Pass123!")
    client.post(
        "/api/items",
        json={
            "reportType": "FOUND",
            "title": "Casio G-Shock Black Watch",
            "category": "Jewelry & Watches",
            "brand": "Casio",
            "color": "Black",
            "locationName": "Gym Locker",
        },
    )

    client.post("/api/auth/logout")
    login_as(client, "alice@test.local", "NewPass123!")
    r_upd = client.put(
        f"/api/items/{lost_id}",
        json={"title": "Casio G-Shock Watch", "brand": "Casio", "color": "Black"},
    )
    assert r_upd.status_code == 200
    assert r_upd.get_json()["matchCount"] >= 1

    # Admin sends & deletes notification, and deletes item
    client.post("/api/auth/logout")
    login_as(client, "admin@test.local", "Admin123!")
    r_send = client.post(
        "/api/admin/notifications/send",
        json={"title": "Campus Alert", "message": "Library desk open until 8 PM"},
    )
    assert r_send.status_code == 201
    assert r_send.get_json()["count"] == 3

    notifs = client.get("/api/admin/notifications").get_json()
    assert len(notifs) >= 3
    assert client.delete(f"/api/admin/notifications/{notifs[0]['id']}").status_code == 200

    assert client.delete(f"/api/items/{lost_id}").status_code == 200
    assert client.get(f"/api/items/{lost_id}").status_code == 404


def test_seed_service_populates_empty_db(app):
    from app.services.seed_service import seed_initial_data

    with app.app_context():
        seed_initial_data(app)
        assert User.query.filter_by(email="admin@smartlostfound.local").first() is not None
        assert Item.query.count() == 6
        # Calling again must not duplicate data
        seed_initial_data(app)
        assert Item.query.count() == 6
