"""Builds the submission workbook (same file from the app download and from run_batch.py)."""
import io
import pandas as pd

REQUIRED = ["Lead_ID", "Client_Name", "Budget", "Timeline", "Purpose", "Projects_Discussed",
            "Location_Preference", "Site_Visit_Status", "Objection_or_Dependency", "Next_Action",
            "Lead_Temperature", "Buying_Probability_0_100", "Confidence_0_100", "Evidence",
            "Suggested_WhatsApp", "Score_Explanation", "Temperature_Rule", "Timeline_Type",
            "Previous_Budget", "Previous_Timeline", "Dependency_Count", "Dependency_1", "Dependency_2",
            "Dependency_3", "Conflict_Flags", "WhatsApp_Check", "Duplicate_Of"]
FIELDS = ["Budget", "Timeline", "Purpose", "Projects_Discussed", "Location_Preference",
          "Site_Visit_Status", "Objection_or_Dependency"]

SCORING_RULES = [
    ("Starting point", "Every lead starts at 50", 0),
    ("Site visit completed / confirmed / tentative / not agreed", "From the remarks", "+25 / +20 / +5 / -5"),
    ("Actively negotiating", "Negotiation in remarks or CRM status", "+15"),
    ("Timeline - Confirmed", "Latest remark, no hedge words: <=2 months / 3-4 / >4", "+15 / +8 / +3"),
    ("Timeline - Tentative", "Latest remark with maybe/probably/if...: <=2 months / 3-4 / >4", "+7 / +4 / +2"),
    ("Timeline - Vague", "e.g. 'sometime next year', 'timeline uncertain'", "0 (no timeline points)"),
    ("Timeline - Deferred", "Not before a date, not for N months, no current plan", "-25"),
    ("Timeline only in previous remark", "Shown for history, never scored (may be outdated)", "0"),
    ("Budget stated", "Latest remark, or previous remark if not contradicted (CRM-only budget: 0)", "+5"),
    ("Budget increased", "Latest budget higher than earlier, same currency", "+5"),
    ("Specific requirement / very interested", "BHK, units, ready unit / 'very interested'", "+5 / +5"),
    ("Hard dependency", "Sale of existing property, funds tied up, waiting for bonus", "-8 each"),
    ("Dependency", "Spouse/family approval or discussion, visit not committed, comparing, flight", "-5 / -3 each"),
    ("Information dependency", "Payment plan, legal/RERA, ROI, liking the unit", "-2 each"),
    ("Budget cannot fit requirement", "Client cannot stretch", "-20"),
    ("No requirement captured / casual enquiry", "", "-25 / -10"),
    ("No intent / do-not-contact", "Not interested, no plan, asked not to be contacted", "-30"),
    ("Bands", "Clamped 2-98. Hot >= 70, Warm 40-69, Cold < 40", ""),
    ("Override: Cold", "Do-not-contact, no intent, deferred purchase, or no requirement -> Cold (score capped 39)", ""),
    ("Override: max Warm", "Hot needs confirmed/completed visit, negotiation or confirmed <=2-month timeline, "
                           "and no hard dependency (score capped 69)", ""),
]


def frames(results):
    out = pd.DataFrame(results)
    all_leads = out[REQUIRED].sort_values("Lead_ID").reset_index(drop=True)
    pr = out.sort_values(["Buying_Probability_0_100", "Confidence_0_100"], ascending=False).reset_index(drop=True)
    pr.insert(0, "Priority_Rank", range(1, len(pr) + 1))
    priority = pr[["Priority_Rank", "Lead_ID", "Client_Name", "Lead_Temperature", "Buying_Probability_0_100",
                   "Confidence_0_100", "Next_Action", "Score_Explanation", "Temperature_Rule"]]
    flags = out[(out.Duplicate_Of != "None") | (out.Conflict_Flags != "None")][
        ["Lead_ID", "Client_Name", "Previous_Budget", "Budget", "Previous_Timeline", "Timeline",
         "Duplicate_Of", "Conflict_Flags"]]
    rules = pd.DataFrame(SCORING_RULES, columns=["Rule", "When it applies", "Points"]).astype(str)
    evidence = pd.DataFrame([{"Lead_ID": r["Lead_ID"], "Field": k, "Value": r[k], "Source": r[f"{k}_Source"],
                              "Evidence": r[f"{k}_Evidence"], "Confidence": r[f"{k}_Confidence"]}
                             for r in results for k in FIELDS])
    return all_leads, priority, flags, rules, evidence


def workbook_bytes(results):
    all_leads, priority, flags, rules, evidence = frames(results)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        all_leads.to_excel(xw, sheet_name="All_Leads_Results", index=False)
        priority.to_excel(xw, sheet_name="Priority_List", index=False)
        evidence.to_excel(xw, sheet_name="Field_Evidence", index=False)
        flags.to_excel(xw, sheet_name="Duplicates_Conflicts", index=False)
        rules.to_excel(xw, sheet_name="Scoring_Rules", index=False)
        for ws in xw.book.worksheets:
            ws.freeze_panes = "B2"
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col[:30])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
    return buf.getvalue()
