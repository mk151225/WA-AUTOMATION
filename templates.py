from database import get_db_connection
from logger import logger

class TemplatesManager:
    @staticmethod
    def get_all_templates():
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM Templates")
            return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error fetching templates: {e}")
            return []
        finally:
            conn.close()

    @staticmethod
    def add_template(name: str, category: str, content: str, is_favorite: bool = False):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO Templates (name, category, content, is_favorite)
                VALUES (?, ?, ?, ?)
            """, (name, category, content, 1 if is_favorite else 0))
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error adding template: {e}")
            return False
        finally:
            conn.close()

    @staticmethod
    def delete_template(template_id: int):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM Templates WHERE id = ?", (template_id,))
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error deleting template: {e}")
            return False
        finally:
            conn.close()
