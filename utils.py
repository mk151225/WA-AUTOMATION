import datetime
from logger import logger

def get_current_time_str() -> str:
    """Returns current time as HH:MM:SS format."""
    return datetime.datetime.now().strftime("%H:%M:%S")

def get_current_date_str() -> str:
    """Returns current date as YYYY-MM-DD format."""
    return datetime.datetime.now().strftime("%Y-%m-%d")

def format_phone_number(number: str, country_code: str = "+91") -> str:
    """Formats a 10-digit number by prepending the country code if not present."""
    if not number.startswith("+"):
        return f"{country_code}{number}"
    return number

def validate_google_sheet_url(url: str) -> bool:
    """Basic validation for Google Sheets URL."""
    return "docs.google.com/spreadsheets" in url

def safe_execute(func, *args, **kwargs):
    """Safely executes a function and logs exceptions."""
    try:
        return func(*args, **kwargs)
    except Exception as e:
        logger.error(f"Error executing {func.__name__}: {e}", exc_info=True)
        return None
