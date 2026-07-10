import os
import sys
from database import init_db
from scheduler import app_scheduler
from gui import App
from logger import logger

def main():
    try:
        logger.info("Starting WhatsApp Automation Pro...")
        
        # Initialize Database
        init_db()
        
        # Start background scheduler
        app_scheduler.start()
        
        # Initialize and run GUI
        app = App()
        app.mainloop()
        
    except Exception as e:
        logger.critical(f"Application crashed: {e}", exc_info=True)
    finally:
        # Stop scheduler cleanly when GUI is closed
        logger.info("Shutting down...")
        app_scheduler.stop()

if __name__ == "__main__":
    main()
