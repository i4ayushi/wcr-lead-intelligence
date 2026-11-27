"""Before (v1) vs after (v2) on the assessment scenario and on a new lead.
Run:  python demo_before_after.py"""
import sys
import pandas as pd
from legacy_v1.lead_engine_v1 import process as process_v1
from lead_engine import process as process_v2, verify

sys.stdout.reconfigure(encoding="utf-8")

CASES = {
    "Assessment scenario (Task 2)": (
        "Client wants to purchase a property within 2 months with a budget of ₹5 Cr.",
        "Client will proceed only after selling his existing property. His wife also needs to approve "
        "the final decision. Purchase timeline is currently uncertain."),
    "New lead (different wording)": (
        "Budget AED 3M. Wants to buy within 1 month.",
        "Husband must approve before booking. Will buy after selling her flat in Noida. Timeline not decided yet."),
}

ROWS = [("Budget", "Budget", "Budget"), ("Budget source", None, "Budget_Source"),
        ("Timeline", "Timeline", "Timeline"), ("Timeline type", None, "Timeline_Type"),
        ("Previous timeline", None, "Previous_Timeline"),
        ("Dependencies", "Objection_or_Dependency", "Objection_or_Dependency"),
        ("Dependency count", None, "Dependency_Count"),
        ("Conflict flags", "Conflicts_Flagged", "Conflict_Flags"),
        ("Buying probability", "Buying_Probability_0_100", "Buying_Probability_0_100"),
        ("Temperature", "Lead_Temperature", "Lead_Temperature"),
        ("Score explanation", "Score_Explanation", "Score_Explanation"),
        ("WhatsApp", "Suggested_WhatsApp", "Suggested_WhatsApp"),
        ("WhatsApp check", None, "WhatsApp_Check")]


def frame(prev, latest, name="Test Client"):
    return pd.DataFrame([{"Lead_ID": "T001", "Client_Name": name, "Phone": "", "Market": "Gurugram",
                          "Last_Contact_Date": None, "Current_Status": "Follow-up", "Recorded_Project": None,
                          "Recorded_Budget": None, "Previous_Remarks": prev, "Latest_Remarks": latest}])


def compare(prev, latest, name="Test Client"):
    df = frame(prev, latest, name)
    old, new = process_v1(df)[0], process_v2(df)[0]
    table = pd.DataFrame([(label, old.get(k1, "(not in v1)") if k1 else "(not in v1)", new[k2])
                          for label, k1, k2 in ROWS], columns=["Field", "Before (v1)", "After (v2)"])
    return table, verify([new], df)


if __name__ == "__main__":
    for title, (prev, latest) in CASES.items():
        print(f"\n=== {title} ===\nPrevious: {prev}\nLatest:   {latest}\n")
        table, problems = compare(prev, latest, "Riya Sharma" if "New" in title else "Test Client")
        for _, r in table.iterrows():
            print(f"{r.Field:<20} BEFORE: {r['Before (v1)']}\n{'':<20} AFTER:  {r['After (v2)']}\n")
        print("Evidence check (v2):", "passed" if not problems else problems)
