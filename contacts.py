from database import get_db_connection
from logger import logger

class ContactsManager:
    @staticmethod
    def get_all_contacts():
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM Contacts")
            return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error fetching contacts: {e}")
            return []
        finally:
            conn.close()

    @staticmethod
    def add_contact(name: str, phone_number: str, group_name: str = "", tags: str = "", notes: str = ""):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO Contacts (name, phone_number, group_name, tags, notes)
                VALUES (?, ?, ?, ?, ?)
            """, (name, phone_number, group_name, tags, notes))
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error adding contact: {e}")
            return False
        finally:
            conn.close()

    @staticmethod
    def delete_contact(contact_id: int):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM Contacts WHERE id = ?", (contact_id,))
            conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error deleting contact: {e}")
            return False
        finally:
            conn.close()
