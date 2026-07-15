"""
Strava Club Report - weekly running-km fetch (two-app / 20-friend setup)

Reads the "Friends" tab (populated by Code.gs) for each friend's refresh_token,
which Strava app (A or B) they connected through, and their canonical
"member_name" (the exact name used in the "Member Name" column of the
weekly tabs). Refreshes an access token per friend, pulls their Run
activities for the current week, sums distance, and writes each total into
the "Actual (km)" column of the given week's tab - matching by member_name.
Target, Status, Penalty, and the fund totals are left untouched.

Setup:
  pip install requests gspread google-auth --break-system-packages

Environment variables (.env in the project folder, never commit):
  STRAVA_APP_A_CLIENT_ID
  STRAVA_APP_A_CLIENT_SECRET
  STRAVA_APP_B_CLIENT_ID
  STRAVA_APP_B_CLIENT_SECRET
  GOOGLE_SERVICE_ACCOUNT_FILE   (path to the service-account JSON key)
  GOOGLE_SHEET_ID               (the target spreadsheet's ID)

Usage:
  python fetch_strava.py --tab "Week 3 | 6 - 12/7"
"""

import argparse
import os
import time
import unicodedata
from datetime import datetime, timedelta, timezone

import requests
import gspread
from google.oauth2.service_account import Credentials

FRIENDS_SHEET = "Friends"
RAW_LOG_SHEET = "Raw Log"
MEMBER_COLUMN_HEADER = "Member Name"
ACTUAL_COLUMN_HEADER = "Actual (km)"

STRAVA_TOKEN_URL = "https://www.strava.com/oauth/token"
STRAVA_ACTIVITIES_URL = "https://www.strava.com/api/v3/athlete/activities"

APP_CREDENTIALS = {
    "A": {
        "client_id": os.environ["STRAVA_APP_A_CLIENT_ID"],
        "client_secret": os.environ["STRAVA_APP_A_CLIENT_SECRET"],
    },
    "B": {
        "client_id": os.environ["STRAVA_APP_B_CLIENT_ID"],
        "client_secret": os.environ["STRAVA_APP_B_CLIENT_SECRET"],
    },
}


def normalize_name(name):
    decomposed = unicodedata.normalize("NFD", name)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.lower().strip()


def get_week_start_epoch():
    now = datetime.now().astimezone()
    monday = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return int(monday.astimezone(timezone.utc).timestamp())


def open_sheet():
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    creds = Credentials.from_service_account_file(
        os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"], scopes=scopes
    )
    client = gspread.authorize(creds)
    return client.open_by_key(os.environ["GOOGLE_SHEET_ID"])


def find_column(header_row, target_header):
    for idx, header in enumerate(header_row):
        if header.strip().lower() == target_header.lower():
            return idx + 1
    raise ValueError("Column not found in header row: " + target_header)


def refresh_access_token(refresh_token, source_app):
    creds = APP_CREDENTIALS.get(source_app)
    if not creds:
        print("Unknown source app, skipping: " + str(source_app))
        return None

    resp = requests.post(
        STRAVA_TOKEN_URL,
        data={
            "client_id": creds["client_id"],
            "client_secret": creds["client_secret"],
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
        timeout=15,
    )
    if resp.status_code != 200:
        print("Token refresh failed: " + str(resp.status_code) + " " + resp.text)
        return None
    return resp.json()["access_token"]


def fetch_week_runs(access_token, after_epoch):
    activities = []
    page = 1
    while True:
        resp = requests.get(
            STRAVA_ACTIVITIES_URL,
            headers={"Authorization": "Bearer " + access_token},
            params={"after": after_epoch, "per_page": 100, "page": page},
            timeout=15,
        )
        if resp.status_code != 200:
            print("Activity fetch failed: " + str(resp.status_code) + " " + resp.text)
            break
        batch = resp.json()
        if not batch:
            break
        activities.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    result = []
    for a in activities:
        if a.get("type") == "Run" or a.get("sport_type") == "Run":
            result.append(a)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tab", required=True, help="Exact worksheet/tab name for this week")
    args = parser.parse_args()

    after_epoch = get_week_start_epoch()
    sheet = open_sheet()

    friends_ws = sheet.worksheet(FRIENDS_SHEET)
    friends = friends_ws.get_all_records()

    totals_by_name = {}
    raw_rows = []

    for friend in friends:
        member_name = str(friend.get("member_name", "")).strip()
        first_name = friend.get("first_name", "")
        last_name = friend.get("last_name", "")
        refresh_token = friend.get("refresh_token")
        source_app = str(friend.get("source_app", "")).strip()

        if not member_name:
            note = "Skipping " + first_name + " " + last_name
            note = note + ": no member_name set in Friends tab"
            print(note)
            continue

        if not refresh_token or not source_app:
            print("Skipping " + member_name + ": missing refresh_token or source_app")
            continue

        access_token = refresh_access_token(refresh_token, source_app)
        if not access_token:
            print("Skipping " + member_name + ": could not refresh token")
            continue

        runs = fetch_week_runs(access_token, after_epoch)
        total_km = round(sum(r.get("distance", 0) for r in runs) / 1000, 2)
        totals_by_name[normalize_name(member_name)] = total_km

        for r in runs:
            raw_rows.append([
                member_name, r.get("name"), r.get("start_date_local"),
                round(r.get("distance", 0) / 1000, 2),
                round(r.get("moving_time", 0) / 60, 1),
            ])

        time.sleep(0.5)

    week_ws = sheet.worksheet(args.tab)
    all_values = week_ws.get_all_values()
    if not all_values:
        raise ValueError("Tab appears to be empty: " + args.tab)

    header_row = all_values[0]
    member_col = find_column(header_row, MEMBER_COLUMN_HEADER)
    actual_col = find_column(header_row, ACTUAL_COLUMN_HEADER)

    matched_normalized_names = set()
    updated = 0
    for row_idx, row in enumerate(all_values[1:], start=2):
        if member_col - 1 >= len(row):
            continue
        sheet_name = row[member_col - 1].strip()
        if not sheet_name:
            continue
        norm_sheet_name = normalize_name(sheet_name)
        matched_normalized_names.add(norm_sheet_name)
        total_km = totals_by_name.get(norm_sheet_name)
        if total_km is None:
            continue
        week_ws.update_cell(row_idx, actual_col, total_km)
        updated += 1

    unmatched = []
    for n in totals_by_name:
        if n not in matched_normalized_names:
            unmatched.append(n)

    try:
        raw_ws = sheet.worksheet(RAW_LOG_SHEET)
        if raw_rows:
            raw_ws.append_rows(raw_rows, value_input_option="USER_ENTERED")
    except gspread.exceptions.WorksheetNotFound:
        print("No Raw Log tab found - skipping raw log append (this is optional).")

    print("Updated Actual (km) for " + str(updated) + " member(s) in tab: " + args.tab)
    if unmatched:
        print("Warning: connected friend(s) had no matching row in this tab: " + str(unmatched))


if __name__ == "__main__":
    main()
