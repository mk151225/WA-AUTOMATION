import sqlite3
from pathlib import Path
from logger import logger

DB_DIR = Path(__file__).parent / "database"
DB_PATH = DB_DIR / "automation.db"


def get_db_connection() -> sqlite3.Connection:
    """Returns a connection to the SQLite database with Row factory."""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Initialises the full database schema."""
    logger.info("Initializing database schema...")
    conn = get_db_connection()
    try:
        cur = conn.cursor()

        # ── Campaigns (parent) ────────────────────────────────────────────────
        cur.execute("""
            CREATE TABLE IF NOT EXISTS Campaigns (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                name            TEXT    NOT NULL,
                file_path       TEXT    NOT NULL,
                worksheet_name  TEXT,
                description     TEXT,
                created_at      TEXT    DEFAULT (datetime('now','localtime'))
            )
        """)

        # ── Campaign Schedules (children) ─────────────────────────────────────
        # status: Pending | Running | Completed | Failed | Cancelled | Paused
        cur.execute("""
            CREATE TABLE IF NOT EXISTS CampaignSchedules (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id      INTEGER NOT NULL,
                message_template TEXT    NOT NULL,
                automation_date  TEXT    NOT NULL,
                automation_time  TEXT    NOT NULL,
                message_delay    INTEGER DEFAULT 15,
                description      TEXT,
                browser          TEXT    DEFAULT 'chrome',
                status           TEXT    DEFAULT 'Pending',
                apscheduler_id   TEXT,
                FOREIGN KEY (campaign_id) REFERENCES Campaigns(id) ON DELETE CASCADE
            )
        """)

        # ── Failed Numbers (for retry) ────────────────────────────────────────
        cur.execute("""
            CREATE TABLE IF NOT EXISTS FailedNumbers (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                schedule_id INTEGER NOT NULL,
                phone       TEXT    NOT NULL,
                error       TEXT,
                created_at  TEXT    DEFAULT (datetime('now','localtime')),
                FOREIGN KEY (schedule_id) REFERENCES CampaignSchedules(id) ON DELETE CASCADE
            )
        """)

        # ── History ────────────────────────────────────────────────────────────
        cur.execute("""
            CREATE TABLE IF NOT EXISTS History (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                schedule_id    INTEGER,
                campaign_name  TEXT    NOT NULL,
                file_name      TEXT,
                phone_number   TEXT    NOT NULL,
                message        TEXT    NOT NULL,
                execution_date TEXT    NOT NULL,
                execution_time TEXT    NOT NULL,
                status         TEXT    NOT NULL,
                errors         TEXT,
                FOREIGN KEY (schedule_id) REFERENCES CampaignSchedules(id) ON DELETE SET NULL
            )
        """)

        # ── Settings (key-value) ───────────────────────────────────────────────
        cur.execute("""
            CREATE TABLE IF NOT EXISTS Settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        defaults = {
            "theme":               "Dark",
            "theme_color":         "blue",
            "default_country_code": "+91",
            "browser":             "chrome",
        }
        for k, v in defaults.items():
            cur.execute("INSERT OR IGNORE INTO Settings (key, value) VALUES (?, ?)", (k, v))

        conn.commit()
        logger.info("Database schema initialized successfully.")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}", exc_info=True)
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
