from database import get_db_connection
from logger import logger

class SettingsManager:
    @staticmethod
    def get_all_settings():
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT key, value FROM Settings")
            return {row['key']: row['value'] for row in cursor.fetchall()}
        except Exception as e:
            logger.error(f"Error fetching settings: {e}")
            return {}
        finally:
            conn.close()

    @staticmethod
    def get_setting(key: str, default: str = ""):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM Settings WHERE key = ?", (key,))
            result = cursor.fetchone()
            return result['value'] if result else default
        except Exception as e:
            logger.error(f"Error fetching setting {key}: {e}")
            return default
        finally:
            conn.close()

    @staticmethod
    def update_setting(key: str, value: str):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO Settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """, (key, value))
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error updating setting {key}: {e}")
            return False
        finally:
            conn.close()
