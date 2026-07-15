# Strava Club Report — AI Automation Playbook

A worked example of building an AI-orchestrated automation with Claude/Cowork, using four building blocks: **rules**, **skills**, **MCP connectors**, and **schedules**. Use this project as the teaching template for friends who want to learn the pattern without needing to code.

## 1. The four building blocks, explained simply

**Rules** — a project instructions file (`CLAUDE.md`) that tells Claude the fixed facts about this project: which Strava club, which Google Sheet, which Canva template, what "weekly" means, how to format the report. Claude reads this automatically every time it works in the project folder, so you never have to re-explain the setup.

**Skills** — a packaged, reusable procedure (`SKILL.md`) that says "when asked to generate the weekly report, do these steps in this order." A skill turns a multi-step workflow into a one-line request ("run the weekly Strava report") that anyone — even someone who's never seen the underlying scripts — can trigger.

**MCP (Model Context Protocol)** — the standard way Claude connects to outside tools and accounts. Canva has an official MCP connector, so Claude can open, autofill, and export your Canva template directly. Strava and Google Sheets don't have MCP connectors available right now, so those two legs are small custom scripts instead — still automated, just not through MCP.

**Schedule** — a recurring trigger (Cowork's scheduled task) that runs the skill automatically every week, with no one needing to remember to ask for it.

## 2. Architecture overview

```
 Strava API                                          Google Sheet                 Canva
(per-friend OAuth,      →  Actual (km)  ────────→   (one tab per week:      →   (brand template,
 Actual km)                                          Member | Target | Actual |   autofilled from
                                                      Status | Penalty, plus       this week's tab)
 Facebook group post   →  Target (km)  ────────→     fund totals)                     ↓
(manual paste, no API)                                     ↑                          ↓
      ↑                                                    │                          ↓
      └── you paste comments, "extract-fb-targets"          │                          ↓
          skill parses + confirms with you ─────────────────┘                          ↓
      └──────────────── Cowork scheduled task (weekly) runs "strava-weekly-report" ─────┘
                         for the Actual side; the Target side is triggered by you
                         pasting the FB thread, since that step can't be unattended
```

Two inputs feed the same weekly tab: Actual (km) is fully automated (Strava, on schedule). Target (km) needs a human in the loop once a week — you copy the Facebook comment thread and paste it to Claude, which parses it and confirms before writing. Status, Penalty, and the fund totals are left as existing sheet formulas (see section 12) rather than recomputed by script.

## 3. What already exists vs. what to build

You already have: a Strava API app (client ID/secret), a Google Sheet, and a Canva template. What's left is the glue:

| Piece | Status | How it's built |
|---|---|---|
| Strava data pull (Actual km) | Built | `scripts/fetch_strava.py` — writes into the real per-week tab layout (section 12), matching each friend to their row via a `member_name` column in the `Friends` tab |
| Facebook target extraction (Target km) | Built | `skills/extract-fb-targets/SKILL.md` + `scripts/update_sheet.py` |
| Google Sheet update | Built | `scripts/update_sheet.py` (targets) and `scripts/fetch_strava.py` (actuals) both write only their one column, never touching Status/Penalty/fund totals |
| Canva autofill + export | To build | Canva MCP connector (needs a one-time "Connect" in Cowork) |
| Rules file | To build | `CLAUDE.md` in this project folder |
| Weekly orchestration skill | To build | `SKILL.md` describing the weekly procedure end to end |
| Schedule | To build | One Cowork scheduled task, weekly, for the Strava/Actual side only |

## 4. Strava data: the one important caveat

Strava's **club activity feed** (`GET /clubs/{id}/activities`) is the easiest path — it only needs your own token, not each friend's login. But it's deliberately limited: each entry gives first name + last-initial only (no stable athlete ID), distance/time/elevation/type, but **no timestamp and no date-range filter** — it just returns the most recent activities. That's fine for a "who's been active recently" snapshot, but it means the "weekly cutoff" is approximate (you're taking a snapshot each Monday, not querying "last Mon–Sun" precisely), and you can't backfill history if a run gets missed.

The richer alternative is having each friend individually connect your Strava app (OAuth), which unlocks real athlete IDs, exact `start_date`, and full activity history per person via `/athlete/activities`. Trade-off: every friend has to click through a one-time Strava authorization, and a new Strava app is capped at **10 connected athletes** before Strava requires an app review to go further.

Recommendation: start with the club activity feed for the MVP (zero friend setup, matches "non-technical" audience), and only move to per-athlete OAuth if you want exact weekly windows or the group grows past what the feed conveniently shows.

Also worth knowing: Strava's default rate limit is 100 requests/15 min and 1,000/day (non-upload endpoints), rising to 200/15min and 2,000/day once you enable multi-athlete mode. A once-a-week pull is nowhere near this ceiling, so it's a non-issue at this scale.

## 5. Credentials — where they live

Since the schedule runs unattended, secrets need to sit in files Claude can read at run time rather than being typed into chat each time:

- Strava `client_id` / `client_secret` / `refresh_token` → a local `.env` file inside this project folder (never pasted into chat, never committed if this folder is ever put under git — add `.gitignore`).
- Google Sheets → a service-account JSON key file in this folder; share the target Sheet with the service account's email as Editor.
- Canva → handled by Cowork's Canva MCP connector, which stores the OAuth connection itself after a one-time "Connect" click — no key file needed on your side.

This is reasonable security for a personal/friends project, but it is not enterprise-grade secret storage — don't reuse these credentials for anything sensitive, and revoke/rotate them if you ever share this folder.

## 6. Suggested file layout

```
Strava_Club_Report/
├── CLAUDE.md                 # the "rules" — project facts & conventions
├── .env                       # Strava credentials (gitignored)
├── google-service-account.json
├── skills/
│   ├── strava-weekly-report/
│   │   └── SKILL.md           # scheduled: pulls Actual (km) per friend
│   └── extract-fb-targets/
│       └── SKILL.md           # manual-trigger: parses pasted FB comments into Target (km)
├── scripts/
│   ├── fetch_strava.py        # pull each friend's weekly running km
│   └── update_sheet.py        # write Target (km) values into the current week's tab
└── reports/
    └── 2026-07-13_weekly_report.png   # each week's exported Canva output
```

## Real Google Sheet layout (from the live sheet)

One tab per week, named like `Week 3 | 6 - 12/7`. Each tab has a small fund
summary at the top (Penalty Fee/Fail, Total Fund This Week, Previous Weeks
Fund, Total Fund All Time) followed by the member table:

`Member Name | Target (km) | Actual (km) | Status | Penalty`

Status and Penalty already appear to be formulas (Status = Pass if Actual ≥
Target, Fail otherwise; Penalty = the fixed fee if Fail, 0 if Pass; some
rows are marked `skip` with `-`/`-` and excluded from penalty). Both scripts
in this project are written to leave Status/Penalty/fund totals alone and
only ever write Target or Actual values — confirm with a quick look at the
sheet's cell formulas that this assumption holds before relying on it.

## 7. `CLAUDE.md` (rules) — starter content

```markdown
# Strava Club Report — Project Rules

- Strava club ID: <fill in>
- Reporting window: every Monday, covering the prior 7 days (best-effort — the
  club activity feed doesn't support exact date filtering, so treat this as a
  snapshot, not a precise ledger).
- Google Sheet: <sheet name/ID>. Tabs: "Raw Log" (append-only, one row per
  activity, never overwritten) and "Weekly Summary" (this week's leaderboard).
- Canva brand template: <template name/ID>. Autofill fields: top 3 by
  distance, total group distance, total group elevation, activity count.
- Output: export the filled design as PNG, save to /reports with the week's
  date, and tell the user where it landed.
- If Strava auth fails or a friend has no activity data, skip them and note
  it in the summary rather than failing the whole run.
```

## 8. Skills — two, split by what can be automated

**`strava-weekly-report`** (scheduled, fills Actual):

```markdown
---
name: strava-weekly-report
description: Pull this week's per-friend Strava running data and write it into the current week's tab, then generate the Canva weekly report. Use on the Monday schedule.
---

1. Run scripts/fetch_strava.py to pull each connected friend's Run
   activities for the current week and sum distance to km.
2. Write each friend's total into the "Actual (km)" column of the current
   week's tab (matching the tab-name convention, e.g. "Week 3 | 6 - 12/7").
   Do not touch Target, Status, Penalty, or the fund totals.
3. Using the Canva MCP co