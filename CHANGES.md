# v2 – Corrections for the Final Practical Assessment

All changes are rule/pattern based. No Lead_ID or expected output is hard-coded. The original v1 engine is kept in `legacy_v1/` only for the before/after comparison.

## Task 1 – Buying score logic
- Each timeline is classified as **Confirmed**, **Tentative** (hedge words: maybe, probably, if, might…), **Vague** ("sometime next year", "timeline uncertain/not decided") or **Deferred** ("not before Dec 2027", "no investment for 12 months", "no plan").
- Points: Confirmed +15 / +8 / +3 (≤2 months / 3–4 months / later). Tentative +7 / +4 / +2. **Vague 0**. Deferred −25.
- **Only the latest remark's timeline is scored.** A timeline that appears only in the previous remark is shown for history but gives 0 points, because it may be outdated.
- Temperature comes from the corrected score (Hot ≥70, Warm 40–69, Cold <40), then **safety overrides** apply:
  - Do-not-contact, no intent, deferred purchase or no requirement captured → Cold.
  - Hot needs a confirmed or completed visit, negotiation, or a confirmed timeline of ≤2 months, and no hard dependency; otherwise the lead is capped at Warm.
  - The rule that was applied is shown in `Temperature_Rule`.

## Task 2 – Conflict and dependency handling
- Budget, timeline, purpose and site visit are extracted from the previous and the latest remark **separately**.
- Old values are preserved in `Previous_Budget` and `Previous_Timeline`.
- `Conflict_Flags` records every change (e.g. *Timeline changed: previous 'Within 2 months' -> latest 'Uncertain'*), CRM vs remark mismatches, and CRM status vs remark mismatches.
- Each dependency is recorded separately in `Dependency_1..3` and `Dependency_Count`, with its own weight:
  - hard (sale of existing property, funds tied up, waiting for bonus) −8
  - spouse/family approval −5
  - information needed −2
- Spouse/family approval is detected generically ("wife/husband/family … approve/decision").

## Task 3 – Evidence validation
- Every field has `<Field>_Source`: *Client remark (latest)*, *Client remark (previous)*, *CRM column: <name>* or *None*. It also has `<Field>_Evidence` and `<Field>_Confidence`. The same data is in the `Field_Evidence` sheet.
- A value without evidence is turned into `Not Available`.
- `verify()` checks each evidence string against **its own source**: the latest remark, the previous remark, or that CRM column's value.
- **WhatsApp validation:** every amount, day, time, month/year, project and location in the message must exist in that lead's data, the name must match Client_Name, and every "as requested" item must be in the latest remark. If anything fails, the message is replaced with a safe generic message, and `WhatsApp_Check` says why.
- The do-not-contact action no longer calculates a reminder date. It only quotes the client's request and the last contact date from the data.

## Before vs after (assessment scenario)
| | v1 (before) | v2 (after) |
|---|---|---|
| Timeline | Within 2 months (outdated) | Uncertain, type Vague; previous "Within 2 months" preserved |
| Dependencies | only "Must sell existing property first" | 1) Sale of existing property 2) Wife's approval / final decision required |
| Conflict flags | None | Timeline changed: previous → latest |
| Score | 67 (+15 from outdated timeline) | 42 (0 timeline points) |

Run it with `python demo_before_after.py`, or open the app's **Before vs After** tab, which also works for any new lead.

## Tests
`python -m pytest -v` runs 22 tests: the scenario, confirmed/tentative/vague scoring, previous timeline not scored, overrides, CRM vs remark sources, Not Available, WhatsApp validation, a new lead with different wording, and whole-workbook invariants including "original workbook not modified".

The new-lead test found a real bug during development: "within 1 **month**" (singular) was not recognised. It was fixed in the timeline rule.
