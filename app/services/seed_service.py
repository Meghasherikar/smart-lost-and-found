from datetime import datetime, timedelta
from app.extensions import bcrypt, db
from app.models import Claim, DuplicateFlag, Item, Notification, User
from app.services.matching_service import recalculate_and_notify_matches
from app.services.qr_service import ensure_item_qr
from app.services.status_service import create_notification, record_status_change


def seed_initial_data(app):
    """Ensure upload dirs exist and seed default demo/admin accounts only if tables are empty."""
    import os

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["QR_FOLDER"], exist_ok=True)

    # Create admin & demo user only if not present (non-destructive)
    admin = User.query.filter_by(email="admin@smartlostfound.local").first()
    if not admin:
        admin = User(
            name="System Administrator",
            email="admin@smartlostfound.local",
            password_hash=bcrypt.generate_password_hash("Admin123!").decode("utf-8"),
            role="ADMIN",
            phone="+1 (555) 019-2834",
            enabled=True,
        )
        db.session.add(admin)

    demo_user = User.query.filter_by(email="user@smartlostfound.local").first()
    if not demo_user:
        demo_user = User(
            name="Demo Student",
            email="user@smartlostfound.local",
            password_hash=bcrypt.generate_password_hash("User123!").decode("utf-8"),
            role="USER",
            phone="+1 (555) 012-3456",
            enabled=True,
        )
        db.session.add(demo_user)

    finder_user = User.query.filter_by(email="diya.patel@campus.edu").first()
    if not finder_user:
        finder_user = User(
            name="Diya Patel",
            email="diya.patel@campus.edu",
            password_hash=bcrypt.generate_password_hash("User123!").decode("utf-8"),
            role="USER",
            phone="+91 98765 43211",
            enabled=True,
        )
        db.session.add(finder_user)

    db.session.flush()

    # Seed realistic campus items only if database has no items yet
    if Item.query.count() == 0:
        now = datetime.utcnow()
        sample_items = [
            Item(
                user_id=demo_user.id,
                report_type="LOST",
                title="Apple iPhone 14 Pro Max in Blue Case",
                category="Electronics",
                brand="Apple",
                color="Space Black / Blue case",
                description="Lost near Central Library second floor reading room. Has a transparent blue case with a small cat sticker on the back.",
                distinctive_features="Cat sticker on bottom right of case, cracked corner screen protector",
                location_name="Central Library - 2nd Floor",
                latitude=28.6139000,
                longitude=77.2090000,
                date_reported=now - timedelta(days=2),
                status="OPEN",
            ),
            Item(
                user_id=finder_user.id,
                report_type="FOUND",
                title="Found iPhone in Blue Protective Case",
                category="Electronics",
                brand="Apple",
                color="Blue / Black",
                description="Found an iPhone in a dark blue case sitting on a study table near the library window.",
                distinctive_features="Case has a cute cat sticker on corner, slight screen protector damage",
                location_name="Central Library - Reading Hall",
                latitude=28.6141000,
                longitude=77.2092000,
                date_reported=now - timedelta(days=1),
                status="OPEN",
            ),
            Item(
                user_id=demo_user.id,
                report_type="LOST",
                title="Dell XPS 15 Laptop in Grey Sleeve",
                category="Electronics",
                brand="Dell",
                color="Silver / Grey",
                description="Left behind in Computer Science Lab 3 after 4 PM database practical class.",
                distinctive_features="Small scratch on Dell logo, running Ubuntu and Windows dual boot",
                location_name="Computer Science Lab 3",
                latitude=28.6150000,
                longitude=77.2100000,
                date_reported=now - timedelta(days=3),
                status="OPEN",
            ),
            Item(
                user_id=admin.id,
                report_type="FOUND",
                title="Bunch of Keys with Blue Honda Keychain",
                category="Keys",
                brand="Honda",
                color="Silver / Blue",
                description="Found key ring with Honda remote and 3 keys on bench near parking gate B.",
                distinctive_features="Blue metallic carabiner clip with small gym locker tag #42",
                location_name="Campus Gate B Parking",
                latitude=28.6120000,
                longitude=77.2070000,
                date_reported=now - timedelta(hours=8),
                status="OPEN",
            ),
            Item(
                user_id=finder_user.id,
                report_type="FOUND",
                title="Brown Leather Fossil Wallet",
                category="Bags & Wallets",
                brand="Fossil",
                color="Brown",
                description="Found leather wallet on corner booth table in student cafeteria.",
                distinctive_features="Initials A.I. embossed inside flap, contains student ID card",
                location_name="Student Cafeteria Booth 4",
                latitude=28.6131000,
                longitude=77.2086000,
                date_reported=now - timedelta(days=4),
                status="OPEN",
            ),
            Item(
                user_id=demo_user.id,
                report_type="LOST",
                title="Black Milton Thermosteel Water Bottle 1L",
                category="Other",
                brand="Milton",
                color="Matte Black",
                description="Left behind insulated black water bottle in lecture hall 101.",
                distinctive_features="Circular NASA sticker on stainless cap",
                location_name="Lecture Hall 101",
                latitude=28.6145000,
                longitude=77.2095000,
                date_reported=now - timedelta(days=6),
                status="RETURNED",
            ),
        ]

        for it in sample_items:
            db.session.add(it)
        db.session.flush()

        for it in sample_items:
            ensure_item_qr(it)
            from app.models import ItemStatusHistory

            db.session.add(
                ItemStatusHistory(
                    item_id=it.id,
                    previous_status=None,
                    new_status=it.status,
                    changed_by_user_id=it.user_id,
                    changed_by_name="System Seed",
                    remarks=f"Initial {it.report_type} report created",
                )
            )

        db.session.flush()
        recalculate_and_notify_matches(sample_items[0])

    db.session.commit()
