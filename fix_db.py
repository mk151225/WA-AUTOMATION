import sqlite3
conn=sqlite3.connect('m:/INTERN/WhatsAppAutomationPro/database/automation.db')
conn.execute("UPDATE TaskSchedules SET automation_time = REPLACE(automation_time, '.', ':')")
conn.commit()
print("Fixed DB")
