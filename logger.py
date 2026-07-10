import logging
import os
from pathlib import Path
from datetime import datetime

def setup_logger(name: str = "WhatsAppAutomationPro") -> logging.Logger:
    """
    Sets up a logger that logs to both console and a file in the logs/ directory.
    """
    logger = logging.getLogger(name)
    
    # Avoid adding multiple handlers if logger is already set up
    if logger.hasHandlers():
        return logger
        
    logger.setLevel(logging.DEBUG)

    # Create logs directory if it doesn't exist
    log_dir = Path(__file__).parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # Log file name based on current date
    log_file = log_dir / f"app_{datetime.now().strftime('%Y-%m-%d')}.log"

    # Create formatters
    file_formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    console_formatter = logging.Formatter(
        '%(levelname)s: %(message)s'
    )

    # File handler
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(file_formatter)

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(console_formatter)

    # Add handlers to the logger
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger

# Create a default logger instance
logger = setup_logger()
