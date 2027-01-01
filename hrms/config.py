"""Settings, read from environment variables (and an optional .env file)."""
import os
import secrets
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
INSTANCE_DIR = ROOT / "instance"
SEED_DIR = ROOT / "data" / "seed"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Tiny .env reader so we don't need another dependency.

    Lines look like KEY=value. Values already set in the real environment win.
    """
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def get_secret_key() -> str:
    """Use SECRET_KEY from the environment, or make one and keep it in instance/.

    The file is git-ignored, so no secret ever lands in the repo.
    """
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    INSTANCE_DIR.mkdir(exist_ok=True)
    key_file = INSTANCE_DIR / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding="utf-8")
    return key_file.read_text(encoding="utf-8").strip()


def today() -> date:
    """The app's idea of today. HRMS_TODAY overrides it (tests and demos)."""
    override = os.environ.get("HRMS_TODAY")
    if override:
        return date.fromisoformat(override)
    tz = ZoneInfo(os.environ.get("HRMS_TIMEZONE", "Asia/Kolkata"))
    return datetime.now(tz).date()
