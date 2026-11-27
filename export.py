"""Builds the submission workbook (same file from the app download and from run_batch.py)."""
import io
import pandas as pd

REQUIRED = ["Lead_ID", "Client_Name", "Budget", "Timeline", "Purpose", "Projects_Discussed",
            "Location_Preference", "Site_Visit_Status", "Objection_or_Dependency", "Next_Action",
            "Lead_Temperature", "Buying_Probability_0_100", "Confidence_0_100", "Evidence",
            "Suggested_WhatsApp", "Score_Explanation", "Conflicts_Flagged", "Duplicate_Of",
            "Field_Confidence"]

SCORING_RULES = [
    ("Starting point", "Every lead starts at 50", 0),
    ("Site visit completed", "Remark says the visit is completed", 25),
    ("Site visit confirmed", "Client clearly confirmed a visit day/time", 20),
    ("Site visit tentative", "Visit possible but not fixed", 5),
    ("Visit not agreed yet", "Not ready / has not agreed to visit", -5),
    ("Actively negotiating", "Negotiation in remarks or status", 15),
    ("Buying within ~1-2 months", "e.g. within 30 days, within 2 months, this month", 15),
    ("Timeline ~3-4 months", "e.g. within 3-4 months, after Diwali", 5),
    ("Long delay / no plan", "Not before a date, not for 12 months, no current plan", -25),
    ("Vague timeline", "e.g. 'sometime next year'", -10),
    ("Budget stated in remarks", "Client stated a budget", 5),
    ("Budget increased", "Latest budget higher than earlier (same currency)", 5),
    ("Specific requirement", "BHK size, number of units, ready unit", 5),
    ("Very interested", "Remark says 'very interested'", 5),
    ("Budget cannot fit requirement", "Client cannot stretch for the requirement", -20),
    ("No intent / do not contact", "Not interested, no plan, asked not to be contacted", -30),
    ("No requirement captured", "Call later, nothing discussed", -25),
    ("Casual enquiry", "Only casually asked price", -10),
    ("Each open dependency", "Family decision, payment plan, sale of property... (max 4)", -3),
    ("Final range", "Clamped to 2-98. Hot >= 70, Warm 40-69, Cold < 40", 0),
]


def frames(results):
    out = pd.DataFrame(results)
    all_leads = out[REQUIRED].sort_values("Lead_ID").reset_index(drop=True)
    pr = out.sort_values(["Buying_Probability_0_100", "Confidence_0_100"], ascending=False).reset_index(drop=True)
    pr.insert(0, "Priority_Rank", range(1, len(pr) + 1))
    priority = pr[["Priority_Rank", "Lead_ID", "Client_Name", "Lead_Temperature", "Buying_Probability_0_100",
                   "Confidence_0_100", "Next_Action", "Score_Explanation"]]
    flags = out[(out.Duplicate_Of != "None") | (out.Conflicts_Flagged != "None")][
        ["Lead_ID", "Client_Name", "Duplicate_Of", "Conflicts_Flagged"]]
    rules = pd.DataFrame(SCORING_RULES, columns=["Rule", "When it applies", "Points"])
    return all_leads, priority, flags, rules


def workbook_bytes(results):
    all_leads, priority, flags, rules = frames(results)
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        all_leads.to_excel(xw, sheet_name="All_Leads_Results", index=False)
        priority.to_excel(xw, sheet_name="Priority_List", index=False)
        flags.to_excel(xw, sheet_name="Duplicates_Conflicts", index=False)
        rules.to_excel(xw, sheet_name="Scoring_Rules", index=False)
        for ws in xw.book.worksheets:
            ws.freeze_panes = "B2"
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col[:30])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
    return buf.getvalue()
