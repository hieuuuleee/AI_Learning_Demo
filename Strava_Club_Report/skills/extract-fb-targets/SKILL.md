---
name: extract-fb-targets
description: Parse a manually-pasted Facebook group comment thread (weekly target registration) and write each member's target km into the current week's Google Sheet tab. Use when the user pastes a block of Facebook comments after posting the weekly challenge post.
---

# Extract weekly targets from a pasted Facebook comment thread

## When this runs

The user copies the comment thread under this week's Facebook group post
(top-level replies only) and pastes it into chat, asking to log this week's
targets. There is no Facebook API call involved — the user already has
legitimate access to their own group; this skill only does text extraction
on content they pasted themselves.

The pasted text is messy: each comment looks roughly like

```
[Author Name](https://www.facebook.com/groups/.../user/12345/?__cft__[0]=...)
 ·
<comment text, casual Vietnamese>

* Reply
```

and comment text can itself contain `[Other Name](url)` links — those are
@-mentions inside the comment, not separate registrations.

## Extraction rules

1. **Identify the author of each comment block**: only the `[Name](url)`
   that appears immediately before the ` · ` separator at the start of a
   block is the author. Any `[Name](url)` appearing later, inside the
   comment body, is an @-mention — ignore it as a registration source, but
   it's fine to leave it as context.

2. **Find a target number in the comment body.** Look for a number
   (Vietnamese decimal commas like `11,1` mean `11.1`) followed by, or near,
   one of: `km`, `cây` (colloquial for km), or a bare `k` suffix used as
   shorthand for km (e.g. `10k`, `75k`). Convert to a plain number of km.

3. **Detect a skip/off week** instead of a number: words like `off`, `nghỉ`,
   `xin nghỉ`, `không chạy`, or similar phrasing meaning "sitting this week
   out." Record this as a skip (maps to `-` in the sheet, matching how the
   sheet already marks skipped members), not a 0.

4. **Ignore comments with neither a number nor a skip signal** — these are
   banter/reactions (e.g. "gánh team", a thumbs up, a tag with no content)
   and should not overwrite anything.

5. **Last valid value wins per author.** If the same author posts twice and
   the second comment has a real number or skip signal, that replaces the
   first. If the second comment has neither, leave their first value alone.

6. **Match each author name to the sheet's roster** ("Member Name" column
   in the current week's tab). Names in comments are casual/shortened and
   won't always match exactly — allow for: word order flipped (e.g.
   "Trương Phong" in a comment vs. "Phong Trương" in the sheet), missing
   middle names, missing diacritics, and short/nicknames. Prefer high
   confidence matches; if a name could plausibly refer to more than one
   roster row, or doesn't clearly match anyone, do not guess — flag it.

7. **Always show a confirmation table before writing anything**, with
   columns: comment author, detected value, matched roster member,
   confidence (high/medium/low). Call out explicitly: any low-confidence
   match, any roster member who didn't comment at all this round (no
   update for them), and any comment that was ignored as banter. Wait for
   the user to confirm or correct before touching the sheet — there's a
   real cash penalty tied to these numbers, so silent guessing is not
   acceptable here.

## Writing to the sheet

Once confirmed, call `scripts/update_sheet.py` with the confirmed
`member_name -> value` mapping and the current week's tab name (ask the
user which tab if it isn't obvious, e.g. "Week 3 | 6 - 12/7"). The script
only touches the "Target (km)" column for matching rows — it does not
touch Actual, Status, or Penalty, since those are either filled by the
`strava-weekly-report` skill or computed by existing formulas in the
sheet.

## Worked example

Given the sample thread this skill was built against, the correct output
is:

| Comment author | Value | Matched member | Confidence |
|---|---|---|---|
| Tín | 10 | Tin Ngo | medium |
| Hòa Nguyễn | 10 | Hoa Nguyen | high |
| Phạm Lê Na | skip | Na Lê | high |
| Nguyễn Thy Linh | 11.1 | Thy Linh | high |
| Trương Phong | 13 | Phong Trương | high |
| Nhung Nguyen | 12 | Nhun Nguyễn | medium |
| Tiến Nam | 12 | (no confident match — flag) | low |
| Hiếu Lê | 75 | Hieu Le | high |

Nhung Nguyen's second comment ("gánh team", no number) is correctly
ignored rather than overwriting her 12.
