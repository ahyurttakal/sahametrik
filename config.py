import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "degistir-bu-anahtari")
    # Render'da kalici disk yoksa SQLite calisma dizininde tutulur;
    # DATABASE_URL tanimliysa (or. Render PostgreSQL) o kullanilir.
    _default_db = "sqlite:///" + os.path.join(BASE_DIR, "instance", "sahametrik.db")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", _default_db)
    if SQLALCHEMY_DATABASE_URI.startswith("postgres://"):
        SQLALCHEMY_DATABASE_URI = SQLALCHEMY_DATABASE_URI.replace(
            "postgres://", "postgresql://", 1)

    ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
    ADMIN_PASS = os.environ.get("ADMIN_PASS", "sahametrik2026")

    SEED_DIR = os.path.join(BASE_DIR, "seed")
    MAX_CONTENT_LENGTH = 32 * 1024 * 1024  # 32 MB yukleme siniri
