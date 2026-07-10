from database import get_db_connection
from logger import logger

class HistoryManager:
    @staticmethod
    def get_all_history():
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM History ORDER BY id DESC")
            return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error fetching history: {e}")
            return []
        finally:
            conn.close()

    @staticmethod
    def clear_history():
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM History")
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error clearing history: {e}")
            return False
        finally:
            conn.close()
