import os
from config import Config
from migrations.migrate import apply_safe_migrations, ensure_mysql_database
from app import create_app
from app.services.seed_service import seed_initial_data


def bootstrap():
    if Config.SQLALCHEMY_DATABASE_URI.startswith("mysql"):
        ensure_mysql_database()
    application = create_app(Config, init_db=False)
    apply_safe_migrations(application)
    with application.app_context():
        seed_initial_data(application)
    return application


app = bootstrap() if os.getenv("AUTO_BOOTSTRAP", "1") == "1" else create_app(Config, init_db=False)

if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "true").lower() == "true"
    app.run(host=host, port=port, debug=debug)
