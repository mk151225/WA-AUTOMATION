import re
from typing import List, Tuple, Dict, Any


# ─── Cleaning ──────────────────────────────────────────────────────────────────

def clean_number(raw: str) -> str:
    """
    Cleans a raw cell value into a normalised 10-digit Indian mobile number.
    Strips: +91, 91 prefix, country code, spaces, dashes, dots, parentheses,
            leading zero.
    Returns the cleaned string (may still be invalid – caller validates).
    """
    s = str(raw).strip()
    # Remove common separators and formatting chars
    s = re.sub(r"[\s\-().+]", "", s)
    # Remove leading country codes
    if s.startswith("91") and len(s) == 12:
        s = s[2:]
    if s.startswith("0") and len(s) == 11:
        s = s[1:]
    return s


def is_valid_indian_mobile(s: str) -> bool:
    """Returns True if s is exactly 10 digits starting with 6-9."""
    return bool(re.fullmatch(r"[6-9]\d{9}", s))


# ─── Extraction from plain text ────────────────────────────────────────────────

def extract_indian_mobile_numbers(text: str) -> List[str]:
    """
    Finds all valid 10-digit Indian mobile numbers embedded in text.
    Applies cleaning heuristics first, then validates.
    """
    # Find all digit-like sequences (possibly with separators)
    raw_matches = re.findall(r"[\d\s\-().+]{10,15}", text)
    results = []
    for m in raw_matches:
        cleaned = clean_number(m)
        if is_valid_indian_mobile(cleaned):
            results.append(cleaned)
    return results


def deduplicate_numbers(numbers: List[str]) -> List[str]:
    seen = set()
    unique = []
    for n in numbers:
        if n not in seen:
            seen.add(n)
            unique.append(n)
    return unique


# ─── Per-row extraction (for message variables) ────────────────────────────────

def extract_numbers_with_row_data(
    rows: List[Dict[str, Any]],
    columns: List[str]
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Scans a list of row-dicts for valid phone numbers.
    For each row that contains a phone number, returns a dict with:
        { 'phone': '9042368553', 'row': {col: val, ...} }

    Also returns stats:
        { 'total_rows', 'raw_found', 'duplicates', 'unique', 'invalid' }
    """
    seen: set = set()
    found_with_data: List[Dict[str, Any]] = []
    raw_found = 0
    invalid = 0

    for row in rows:
        row_str = " ".join(str(v) for v in row.values())
        # Extract candidates from entire row string
        candidates = extract_indian_mobile_numbers(row_str)

        if not candidates:
            continue

        # Take the first valid number found in this row
        phone = candidates[0]
        raw_found += len(candidates)

        if phone in seen:
            continue  # duplicate

        # Extra cross-check: validate individually
        if not is_valid_indian_mobile(phone):
            invalid += 1
            continue

        seen.add(phone)
        found_with_data.append({"phone": phone, "row": row})

    duplicates = raw_found - len(found_with_data) - invalid

    stats = {
        "total_rows": len(rows),
        "raw_found":  raw_found,
        "duplicates": max(0, duplicates),
        "unique":     len(found_with_data),
        "invalid":    invalid,
    }
    return found_with_data, stats
