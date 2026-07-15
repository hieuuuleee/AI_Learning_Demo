"""
Strava Club Report — write Target (km) values into a weekly tab.

Used by the extract-fb-targets skill after the user has confirmed the
comment-to-member mapping in chat. Only touches the "Target (km)" column
for rows matching the given member names — Actual/Status/Penalty are left
alone (Status/Penalty are expected to already be formulas in the sheet;
Actual is filled separately by fetch_strava.py).

Usage:
  python update_sheet.py --tab "Week 3 | 6 - 12/7" --targets targets.json

targets.json looks like:
  {
    "Tin Ngo": 10,
    "Hoa Nguyen": 10,
    "Na Le": "-",
    "Thy Linh": 11.1,
    "Phong Truong": 13,
    "Nhun Nguyen": 12,
    "Hieu Le": 75
  }

Environment variables (.env in the project folder, never commit):
  GOOGLE_SERVICE_ACCOUNT_FILE   # path to the service-account JSON key
  GOOGLE_SHEET_ID                # the target spreadsheet's ID
"""

import argparse
import json
import os
import unicodedata

import gspread
from google.oauth2.service_account import Credentials

MEMBER_COLUMN_HEADER = "Member Name"
TARGET_COLUMN_HEADER = "Target (km)"


def normalize_name(name: str) -> str:
    """Lowercase + strip diacritics, for tolerant matching against the roster."""
    decomposed = unicodedata.normalize("NFD", name)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.lower().strip()


def open_sheet():
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_file(
        os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"], scopes=scopes
    )
    client = gspread.authorize(creds)
    return client.open_by_key(os.environ["GOOGLE_SHEET_ID"])


def find_column(header_row: list[str], target_header: str) -> int:
    for idx, header in enumerate(header_row):
        if header.strip().lower() == target_header.lower():
            return idx + 1  # gspread columns are 1-indexed
    raise ValueError(f'Column "{target_header}" not found in header row: {header_row}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tab", required=True, help="Exact worksheet/tab name for this week")
    parser.add_argument("--targets", required=True, help="Path to a JSON file of member_name -> value")
    args = parser.parse_args()

    with open(args.targets, encoding="utf-8") as f:
        targets = json.load(f)

    sheet = open_sheet()
    ws = sheet.worksheet(args.tab)
    all_values = ws.get_all_values()
    if not all_values:
        raise ValueError(f'Tab "{args.tab}" appears to be empty.')

    header_row = all_values[0]
    member_col = find_column(header_row, MEMBER_COLUMN_HEADER)
    target_col = find_column(header_row, TARGET_COLUMN_HEADER)

    # Build normalized-name -> row-number lookup from the sheet's roster
    roster_rows = {}
    for row_idx, row in enumerate(all_values[1:], start=2):
        if member_col - 1 < len(row) and row[member_col - 1].strip():
            roster_rows[normalize_name(row[member_col - 1])] = row_idx

    updates = []
    unmatched = []
    for name, value in targets.items():
        row_idx = roster_rows.get(normalize_name(name))
        if row_idx is None:
            unmatched.append(name)
            continue
        updates.append({"row": row_idx, "value": value})

    for u in updates:
        ws.update_cell(u["row"], target_col, u["value"])

    print(f"Updated {len(updates)} row(s) in \"{args.tab}\".")
    if unmatched:
        print(f"Could not match {len(unmatched)} name(s) to the roster, skipped: {unmatched}")


if __name__ == "__main__":
    main()
