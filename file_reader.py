import pandas as pd
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from logger import logger
from mobile_extractor import extract_numbers_with_row_data


# ─── Metadata ──────────────────────────────────────────────────────────────────

def get_file_metadata(file_path: str) -> dict:
    """Returns file-level metadata (size, sheets, etc.)."""
    path = Path(file_path)
    if not path.exists():
        return {}
    stats = path.stat()
    meta = {
        "file_name":     path.name,
        "file_path":     str(path),
        "file_size":     f"{stats.st_size / 1024:.2f} KB",
        "last_modified": pd.to_datetime(stats.st_mtime, unit="s").strftime("%Y-%m-%d %H:%M:%S"),
        "worksheets":    [],
    }
    try:
        if path.suffix.lower() in (".xlsx", ".xls"):
            xl = pd.ExcelFile(path)
            meta["worksheets"] = xl.sheet_names
    except Exception as e:
        logger.error(f"Error reading Excel metadata: {e}")
    return meta


# ─── Read as rows ──────────────────────────────────────────────────────────────

def read_rows(file_path: str, worksheet_name: Optional[str] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Reads the file and returns:
        ( list_of_row_dicts, list_of_column_headers )
    Each row dict maps column_name → cell_value (as string).
    """
    path = Path(file_path)
    try:
        if path.suffix.lower() == ".csv":
            df = pd.read_csv(path, dtype=str)
        elif path.suffix.lower() in (".xlsx", ".xls"):
            df = pd.read_excel(path, sheet_name=worksheet_name or 0, dtype=str)
        else:
            logger.error(f"Unsupported file type: {path.suffix}")
            return [], []

        df = df.fillna("")
        columns = list(df.columns)
        rows = df.to_dict(orient="records")
        return rows, columns

    except Exception as e:
        logger.error(f"Error reading file {file_path}: {e}", exc_info=True)
        return [], []


# ─── Rich extraction (numbers + variables + stats) ─────────────────────────────

def extract_data_from_file(
    file_path: str,
    worksheet_name: Optional[str] = None
) -> Tuple[List[Dict[str, Any]], List[str], Dict[str, int]]:
    """
    Returns:
        entries   – list of { 'phone': '9042368553', 'row': {col: val} }
        columns   – detected column headers (to show as available variables)
        stats     – { total_rows, raw_found, duplicates, unique, invalid }
    """
    rows, columns = read_rows(file_path, worksheet_name)
    if not rows:
        return [], columns, {"total_rows": 0, "raw_found": 0, "duplicates": 0, "unique": 0, "invalid": 0}

    entries, stats = extract_numbers_with_row_data(rows, columns)
    return entries, columns, stats


# ─── Simple flat list (backward compat) ───────────────────────────────────────

def extract_numbers_from_file(file_path: str, worksheet_name: Optional[str] = None) -> Optional[List[str]]:
    """Returns a simple list of unique phone numbers (no row data)."""
    entries, _, _ = extract_data_from_file(file_path, worksheet_name)
    if entries is None:
        return None
    return [e["phone"] for e in entries]
