import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)


def normalize_database_url(url: str | None) -> str | None:
    """Normalize provider database URLs (postgres:// -> postgresql://, mysql:// -> mysql+pymysql://)."""
    if not url:
        return url
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    if url.startswith("mysql://"):
        return url.replace("mysql://", "mysql+pymysql://", 1)
    return url


def _engine_options_for_uri(uri: str | None) -> dict:
    """Configure connection pooling and TLS (required by TiDB Cloud / managed MySQL)."""
    if not uri or uri.startswith("sqlite"):
        return {}
    opts: dict = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }
    if uri.startswith("mysql+pymysql://"):
        opts["pool_size"] = 5
        opts["max_overflow"] = 10
        if "ssl" not in uri:
            ca_path = os.environ.get("DB_SSL_CA")
            if not ca_path:
                try:
                    import certifi
                    ca_path = certifi.where()
                except ImportError:
                    ca_path = "/etc/ssl/certs/ca-certificates.crt"
            opts["connect_args"] = {"ssl": {"ca": ca_path}}
    elif uri.startswith("postgresql://"):
        opts["pool_size"] = 10
        opts["max_overflow"] = 20
    return opts


class Config:
    """Base configuration shared across environments."""

    APP_NAME = "RuralConnect"
    APP_TAGLINE = "Connecting People. Creating Opportunities."
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-secret-change-in-production")

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_RECORD_QUERIES = False

    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # Uploads stored outside static directory for security
    UPLOAD_FOLDER = os.environ.get(
        "UPLOAD_FOLDER", str(BASE_DIR / "instance" / "uploads")
    )
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB limit
    ALLOWED_RESUME_EXTENSIONS = {"pdf", "doc", "docx"}
    ALLOWED_DOC_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
    ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

    # Session & cookie defaults
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"

    # Rate limiting
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    # Localization
    DEFAULT_LANGUAGE = "en"
    TRANSLATIONS_DIR = str(BASE_DIR / "translations")

    # Pagination
    JOBS_PER_PAGE = 12


class DevelopmentConfig(Config):
    """Local development configuration (uses local instance DB unless DATABASE_URL is set)."""

    DEBUG = True
    _dev_db = normalize_database_url(os.environ.get("DATABASE_URL"))
    SQLALCHEMY_DATABASE_URI = (
        _dev_db or f"sqlite:///{BASE_DIR / 'instance' / 'ruralconnect_dev.db'}"
    )
    SQLALCHEMY_ENGINE_OPTIONS = _engine_options_for_uri(SQLALCHEMY_DATABASE_URI)


class TestingConfig(Config):
    """Isolated automated testing configuration."""

    TESTING = True
    DEBUG = False
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    _test_db = normalize_database_url(os.environ.get("TEST_DATABASE_URL"))
    SQLALCHEMY_DATABASE_URI = _test_db or "sqlite:///:memory:"


class ProductionConfig(Config):
    """Production configuration tailored for Render + PostgreSQL (or TLS-enabled managed DB)."""

    DEBUG = False
    TESTING = False
    SECRET_KEY = os.environ.get("SECRET_KEY", "")
    SQLALCHEMY_DATABASE_URI = normalize_database_url(os.environ.get("DATABASE_URL", ""))

    SQLALCHEMY_ENGINE_OPTIONS = _engine_options_for_uri(SQLALCHEMY_DATABASE_URI)

    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
