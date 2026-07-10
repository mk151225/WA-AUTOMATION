import time
import datetime
import os
import re
import urllib.parse
from typing import List, Dict, Any, Optional

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.firefox.service import Service as FirefoxService
from selenium.webdriver.firefox.options import Options as FirefoxOptions
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from webdriver_manager.microsoft import EdgeChromiumDriverManager
from webdriver_manager.firefox import GeckoDriverManager

from logger import logger
from database import get_db_connection
from file_reader import extract_data_from_file
from utils import format_phone_number


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _get_setting(key: str, default: str) -> str:
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT value FROM Settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default
    finally:
        conn.close()


def _set_schedule_status(schedule_id: int, status: str):
    conn = get_db_connection()
    try:
        conn.execute("UPDATE CampaignSchedules SET status=? WHERE id=?", (status, schedule_id))
        conn.commit()
    finally:
        conn.close()


def _log_history(schedule_id: int, campaign_name: str, file_name: str,
                 phone: str, message: str, status: str, errors: str = ""):
    conn = get_db_connection()
    try:
        now = datetime.datetime.now()
        conn.execute("""
            INSERT INTO History
                (schedule_id, campaign_name, file_name, phone_number, message,
                 execution_date, execution_time, status, errors)
            VALUES (?,?,?,?,?,?,?,?,?)
        """, (schedule_id, campaign_name, file_name, phone, message,
              now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"), status, errors))
        conn.commit()
    finally:
        conn.close()


def _log_failed(schedule_id: int, phone: str, error: str):
    conn = get_db_connection()
    try:
        conn.execute(
            "INSERT INTO FailedNumbers (schedule_id, phone, error) VALUES (?,?,?)",
            (schedule_id, phone, error)
        )
        conn.commit()
    finally:
        conn.close()


# ─── Message Variable Substitution ────────────────────────────────────────────

def substitute_variables(template: str, row_data: Dict[str, Any]) -> str:
    """
    Replaces {ColumnName} placeholders with actual row values.
    Any column from the Excel/CSV sheet can be used.
    Missing or empty values are replaced with an empty string.
    """
    def replacer(match):
        key = match.group(1)
        # Case-insensitive lookup
        for col, val in row_data.items():
            if col.strip().lower() == key.strip().lower():
                return str(val) if val else ""
        return ""  # key not found → blank

    return re.sub(r"\{([^}]+)\}", replacer, template)


# ─── Browser factory ──────────────────────────────────────────────────────────

def _build_driver(browser: str = "chrome") -> webdriver.Remote:
    profile_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chrome_profile")
    os.makedirs(profile_path, exist_ok=True)

    b = browser.lower()

    if b == "edge":
        opts = EdgeOptions()
        opts.add_argument(f"user-data-dir={profile_path}")
        opts.add_argument("--disable-infobars")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.add_experimental_option("useAutomationExtension", False)
        driver = webdriver.Edge(
            service=EdgeService(EdgeChromiumDriverManager().install()),
            options=opts
        )

    elif b == "brave":
        brave_path = r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
        opts = ChromeOptions()
        opts.binary_location = brave_path
        opts.add_argument(f"user-data-dir={profile_path}")
        opts.add_argument("--disable-infobars")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.add_experimental_option("useAutomationExtension", False)
        driver = webdriver.Chrome(
            service=ChromeService(ChromeDriverManager().install()),
            options=opts
        )

    elif b == "firefox":
        # Firefox (Experimental) — uses its own profile directory
        firefox_profile_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "firefox_profile")
        os.makedirs(firefox_profile_path, exist_ok=True)
        opts = FirefoxOptions()
        opts.add_argument("-profile")
        opts.add_argument(firefox_profile_path)
        # Suppress automation flag
        opts.set_preference("dom.webdriver.enabled", False)
        opts.set_preference("useAutomationExtension", False)
        driver = webdriver.Firefox(
            service=FirefoxService(GeckoDriverManager().install()),
            options=opts
        )

    else:  # chrome (default)
        opts = ChromeOptions()
        opts.add_argument(f"user-data-dir={profile_path}")
        opts.add_argument("--disable-infobars")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        opts.add_experimental_option("excludeSwitches", ["enable-automation"])
        opts.add_experimental_option("useAutomationExtension", False)
        driver = webdriver.Chrome(
            service=ChromeService(ChromeDriverManager().install()),
            options=opts
        )

    driver.maximize_window()
    return driver


# ─── Single-message send (reusable) ──────────────────────────────────────────

def _send_one(driver, formatted_num: str, message: str, wait_time: int = 40) -> bool:
    """Navigates to a WhatsApp chat and sends the message. Returns True on success."""
    encoded = urllib.parse.quote(message)
    url = f"https://web.whatsapp.com/send?phone={formatted_num}&text={encoded}&app_absent=0"
    driver.get(url)

    # Try multiple selectors for the message input box
    selectors = [
        (By.CSS_SELECTOR, "div[data-tab='10'][contenteditable='true']"),
        (By.CSS_SELECTOR, "div[contenteditable='true'][title='Type a message']"),
        (By.XPATH,         "//div[@contenteditable='true'][@data-tab='10']"),
        (By.XPATH,         "//div[contains(@class,'copyable-text') and @contenteditable='true']"),
    ]
    wait = WebDriverWait(driver, wait_time)
    input_box = None
    for sel_type, sel_val in selectors:
        try:
            input_box = wait.until(EC.element_to_be_clickable((sel_type, sel_val)))
            break
        except Exception:
            continue

    if input_box is None:
        try:
            all_editable = driver.find_elements(By.CSS_SELECTOR, "div[contenteditable='true']")
            if all_editable:
                input_box = all_editable[-1]
        except Exception:
            pass

    if input_box is None:
        return False

    try:
        input_box.click()
        time.sleep(1.0)
        input_box.send_keys(Keys.ENTER)
        time.sleep(0.8)
        return True
    except Exception:
        return False


# ─── Dry Run ──────────────────────────────────────────────────────────────────

def dry_run(schedule_id: int) -> List[Dict[str, Any]]:
    """
    Returns a preview list of messages without sending anything.
    Each item: { phone, message, status: 'Ready' }
    """
    conn = get_db_connection()
    try:
        row = conn.execute("""
            SELECT s.*, c.name AS campaign_name, c.file_path, c.worksheet_name
            FROM CampaignSchedules s
            JOIN Campaigns c ON s.campaign_id = c.id
            WHERE s.id = ?
        """, (schedule_id,)).fetchone()
        if not row:
            return []
        schedule = dict(row)
    finally:
        conn.close()

    entries, _, _ = extract_data_from_file(schedule["file_path"], schedule["worksheet_name"])
    country_code = _get_setting("default_country_code", "+91")
    preview = []
    for entry in entries:
        phone = format_phone_number(entry["phone"], country_code)
        msg = substitute_variables(schedule["message_template"], entry["row"])
        preview.append({"phone": phone, "message": msg, "status": "Ready"})
    return preview


# ─── Execute Schedule ─────────────────────────────────────────────────────────

def execute_schedule(schedule_id: int, test_number: Optional[str] = None):
    """
    Runs the full schedule:
    - test_number: if provided, sends only to this number (Test Mode).
    - Otherwise sends to all extracted numbers from the file.
    Opens Chrome exactly once, loops through all numbers, then closes.
    """
    # ── Load schedule from DB ──────────────────────────────────────────────
    conn = get_db_connection()
    try:
        row = conn.execute("""
            SELECT s.*, c.name AS campaign_name, c.file_path, c.worksheet_name
            FROM CampaignSchedules s
            JOIN Campaigns c ON s.campaign_id = c.id
            WHERE s.id = ?
        """, (schedule_id,)).fetchone()
        if not row:
            logger.error(f"Schedule ID {schedule_id} not found.")
            return
        schedule = dict(row)
    except Exception as e:
        logger.error(f"Error loading schedule {schedule_id}: {e}")
        return
    finally:
        conn.close()

    campaign_name    = schedule["campaign_name"]
    file_path        = schedule["file_path"]
    file_name        = os.path.basename(file_path)
    worksheet_name   = schedule["worksheet_name"]
    message_template = schedule["message_template"]
    delay            = max(5, schedule["message_delay"])
    browser          = schedule.get("browser") or _get_setting("browser", "chrome")

    logger.info(f"Executing Schedule ID {schedule_id} — Campaign: {campaign_name}")
    _set_schedule_status(schedule_id, "Running")

    # ── Extract data ───────────────────────────────────────────────────────
    if test_number:
        entries = [{"phone": test_number, "row": {}}]
    else:
        entries, _, _ = extract_data_from_file(file_path, worksheet_name)
        if not entries:
            logger.warning(f"No numbers found for schedule {schedule_id}.")
            _set_schedule_status(schedule_id, "Failed")
            _log_history(schedule_id, campaign_name, file_name, "N/A",
                         message_template, "Failed", "No numbers found.")
            return

    country_code = _get_setting("default_country_code", "+91")

    # ── Launch browser ONCE ────────────────────────────────────────────────
    driver = None
    try:
        driver = _build_driver(browser)
        driver.get("https://web.whatsapp.com")
        logger.info("Waiting for WhatsApp Web login (scan QR if prompted)…")
        WebDriverWait(driver, 300).until(
            EC.presence_of_element_located((By.ID, "pane-side"))
        )
        logger.info("WhatsApp Web ready.")
        time.sleep(2)

        success, failed = 0, 0

        for entry in entries:
            phone     = format_phone_number(entry["phone"], country_code)
            message   = substitute_variables(message_template, entry["row"])

            logger.info(f"Sending to {phone}…")
            ok = _send_one(driver, phone, message, wait_time=40)

            if ok:
                _log_history(schedule_id, campaign_name, file_name, phone, message, "Success")
                success += 1
            else:
                err = "Could not locate input box or send message."
                _log_history(schedule_id, campaign_name, file_name, phone, message, "Failed", err)
                _log_failed(schedule_id, phone, err)
                failed += 1

            logger.info(f"Waiting {delay}s before next…")
            time.sleep(delay)

        final_status = "Completed" if failed == 0 else ("Failed" if success == 0 else "Completed")
        _set_schedule_status(schedule_id, final_status)
        logger.info(f"Schedule {schedule_id} done — Success: {success}, Failed: {failed}")

    except Exception as e:
        logger.error(f"Critical error in schedule {schedule_id}: {e}", exc_info=True)
        _set_schedule_status(schedule_id, "Failed")
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass


# ─── Retry Failed Numbers ─────────────────────────────────────────────────────

def retry_failed(schedule_id: int):
    """
    Retries all numbers in FailedNumbers for the given schedule.
    Re-reads the original Excel file to restore row data so message variables
    like {NAME} and {AMOUNT} are correctly substituted on retry.
    """
    conn = get_db_connection()
    try:
        failed_rows = conn.execute(
            "SELECT phone FROM FailedNumbers WHERE schedule_id=?", (schedule_id,)
        ).fetchall()
        schedule_row = conn.execute("""
            SELECT s.*, c.name AS campaign_name, c.file_path, c.worksheet_name
            FROM CampaignSchedules s JOIN Campaigns c ON s.campaign_id=c.id
            WHERE s.id=?
        """, (schedule_id,)).fetchone()
    finally:
        conn.close()

    if not failed_rows or not schedule_row:
        return

    schedule      = dict(schedule_row)
    file_name     = os.path.basename(schedule["file_path"])
    campaign_name = schedule["campaign_name"]
    msg_template  = schedule["message_template"]
    delay         = max(5, schedule["message_delay"])
    browser       = schedule.get("browser") or _get_setting("browser", "chrome")

    # ── Build a phone → row_data lookup from the original Excel file ──────────
    failed_phones = {r["phone"] for r in failed_rows}
    phone_to_row: Dict[str, Dict[str, Any]] = {}
    try:
        all_entries, _, _ = extract_data_from_file(schedule["file_path"], schedule["worksheet_name"])
        for entry in all_entries:
            if entry["phone"] in failed_phones:
                phone_to_row[entry["phone"]] = entry["row"]
    except Exception as e:
        logger.warning(f"Could not re-read file for retry row data: {e}")

    # Build entries with restored row data (falls back to empty dict if not found)
    entries = [
        {"phone": r["phone"], "row": phone_to_row.get(r["phone"], {})}
        for r in failed_rows
    ]

    country_code = _get_setting("default_country_code", "+91")

    # Clear old failed entries before retrying
    conn = get_db_connection()
    try:
        conn.execute("DELETE FROM FailedNumbers WHERE schedule_id=?", (schedule_id,))
        conn.commit()
    finally:
        conn.close()

    driver = None
    try:
        driver = _build_driver(browser)
        driver.get("https://web.whatsapp.com")
        WebDriverWait(driver, 300).until(EC.presence_of_element_located((By.ID, "pane-side")))
        time.sleep(2)

        for entry in entries:
            phone   = format_phone_number(entry["phone"], country_code)
            message = substitute_variables(msg_template, entry["row"])
            ok = _send_one(driver, phone, message, wait_time=40)
            status = "Success" if ok else "Failed"
            _log_history(schedule_id, campaign_name, file_name,
                         phone, message, status,
                         "" if ok else "Retry also failed.")
            if not ok:
                _log_failed(schedule_id, entry["phone"], "Retry also failed.")
            time.sleep(delay)

    except Exception as e:
        logger.error(f"Error during retry: {e}", exc_info=True)
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
