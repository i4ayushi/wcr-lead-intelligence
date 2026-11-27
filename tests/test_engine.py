"""Automated tests for the v2 corrections.  Run:  python -m pytest -v
No test hard-codes an engine output for the sample workbook: each test builds its own lead
(or checks a rule that must hold for every lead)."""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app_loader import load  # noqa: E402
from lead_engine import NA, FIELDS, process, verify, validate_whatsapp, clean_row  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKBOOK = os.path.join(HERE, "WCR_AI_Intern_Practical_Candidate_Pack.xlsx")


def lead(prev="", latest="", **kw):
    d = {"Lead_ID": "T001", "Client_Name": "Test Client", "Phone": "", "Market": None,
         "Last_Contact_Date": None, "Current_Status": "", "Recorded_Project": None,
         "Recorded_Budget": None, "Previous_Remarks": prev or None, "Latest_Remarks": latest or None}
    d.update(kw)
    df = pd.DataFrame([d])
    r = process(df)[0]
    return r, df


def timeline_points(r):
    return [p for p in r["Score_Explanation"].split("; ") if "timeline" in p]


# ---------------------------------------------------------------- Task 2 scenario (from the brief)
SCENARIO_PREV = "Client wants to purchase a property within 2 months with a budget of ₹5 Cr."
SCENARIO_LATEST = ("Client will proceed only after selling his existing property. His wife also needs to "
                   "approve the final decision. Purchase timeline is currently uncertain.")


def test_scenario_preserves_previous_budget_and_timeline():
    r, _ = lead(SCENARIO_PREV, SCENARIO_LATEST)
    assert "₹5 Cr" in r["Budget"] and r["Budget_Source"] == "Client remark (previous)"
    assert r["Previous_Budget"] == "₹5 Cr"
    assert r["Previous_Timeline"] == "Within 2 months"


def test_scenario_identifies_changed_timeline_and_flags_conflict():
    r, _ = lead(SCENARIO_PREV, SCENARIO_LATEST)
    assert r["Timeline_Type"] == "Vague"
    assert r["Timeline_Source"] == "Client remark (latest)"
    assert "Timeline changed" in r["Conflict_Flags"] and "Within 2 months" in r["Conflict_Flags"]


def test_scenario_records_both_dependencies_separately():
    r, _ = lead(SCENARIO_PREV, SCENARIO_LATEST)
    deps = [r[f"Dependency_{i}"] for i in (1, 2, 3)]
    assert r["Dependency_Count"] == 2
    assert "Sale of existing property" in deps
    assert any("Wife" in d and "approval" in d for d in deps)


def test_scenario_outdated_timeline_not_scored():
    r, df = lead(SCENARIO_PREV, SCENARIO_LATEST)
    assert "+15" not in r["Score_Explanation"]
    assert all(p.startswith("+0") for p in timeline_points(r))
    assert r["Lead_Temperature"] != "Hot"
    assert verify([r], df) == []


# ---------------------------------------------------------------- Task 1 scoring
def test_confirmed_timeline_gets_full_points():
    r, _ = lead(latest="Budget ₹4 Cr. She will buy within 2 months.")
    assert r["Timeline_Type"] == "Confirmed" and "+15 confirmed timeline" in r["Score_Explanation"]


def test_tentative_timeline_handled_separately_with_fewer_points():
    r, _ = lead(latest="Budget ₹4 Cr. She will probably buy within 2 months.")
    assert r["Timeline_Type"] == "Tentative"
    assert "+7 tentative timeline" in r["Score_Explanation"]


@pytest.mark.parametrize("text", ["She may buy sometime next year.", "Maybe next year.",
                                  "Purchase timeline is currently uncertain.", "Timeline not decided yet."])
def test_vague_timeline_gets_no_points(text):
    r, _ = lead(latest="Budget ₹4 Cr. " + text)
    assert r["Timeline_Type"] == "Vague"
    assert all(p.startswith("+0") for p in timeline_points(r))


def test_previous_timeline_does_not_affect_score_when_latest_changes_it():
    r, _ = lead("Wants to buy within 30 days.", "Plans changed. No investment for at least 12 months.")
    assert r["Timeline_Type"] == "Deferred"
    assert "+15" not in r["Score_Explanation"]
    assert r["Lead_Temperature"] == "Cold"


def test_previous_only_timeline_is_shown_but_not_scored():
    r, _ = lead("Wants to buy within 30 days.", "Asked for the brochure.")
    assert r["Timeline_Source"] == "Client remark (previous)"
    assert "not scored" in r["Score_Explanation"] and "+15" not in r["Score_Explanation"]


def test_safety_override_do_not_contact_is_cold_even_with_positive_signals():
    r, _ = lead(latest="Site visit completed. Budget ₹8 Cr. Asked us not to follow up for the next 6 months.")
    assert r["Lead_Temperature"] == "Cold" and r["Buying_Probability_0_100"] < 40
    assert r["Suggested_WhatsApp"].startswith("(No message")


def test_hot_requires_strong_signal():
    r, _ = lead(latest="Very interested. Budget up to ₹9 Cr. Wants a 5 BHK. Budget has increased.",
                prev="Budget ₹5 Cr.")
    assert r["Lead_Temperature"] != "Hot"


# ---------------------------------------------------------------- Task 3 evidence
def test_crm_and_remark_sources_are_distinguished():
    r, df = lead(latest="Call later.", Recorded_Budget="₹6 Cr", Market="Gurugram")
    assert r["Budget_Source"] == "CRM column: Recorded_Budget"
    assert r["Location_Preference_Source"] == "CRM column: Market"
    assert verify([r], df) == []


def test_missing_information_is_not_available_not_invented():
    r, _ = lead(latest="Client said: call later. No budget or project discussed.")
    for k in ("Budget", "Timeline", "Purpose", "Projects_Discussed", "Location_Preference", "Site_Visit_Status"):
        assert r[k] == NA and r[f"{k}_Source"] == "None"


def test_whatsapp_validation_rejects_invented_facts():
    row = clean_row({"Lead_ID": "T", "Client_Name": "Test Client", "Phone": "", "Market": None,
                     "Last_Contact_Date": None, "Current_Status": "", "Recorded_Project": None,
                     "Recorded_Budget": None, "Previous_Remarks": "", "Latest_Remarks": "Budget ₹4 Cr."})
    msg, check = validate_whatsapp("Hi Test, we have a ₹9 Cr unit at DLF Privana on Sunday at 5 PM.", row, [])
    assert check.startswith("Failed") and "₹9 Cr" in check and "DLF Privana" in check
    assert "₹9 Cr" not in msg


# ---------------------------------------------------------------- new lead (dynamic, different wording)
def test_new_lead_with_different_wording():
    r, df = lead("Budget AED 3M. Wants to buy within 1 month.",
                 "Husband must approve before booking. Will buy after selling her flat in Noida. "
                 "Timeline not decided yet.", Client_Name="Riya Sharma", Lead_ID="N001")
    assert "AED 3M" in r["Budget"] and r["Previous_Timeline"] == "Within 1 month"
    assert r["Timeline_Type"] == "Vague" and "Timeline changed" in r["Conflict_Flags"]
    deps = [r[f"Dependency_{i}"] for i in (1, 2, 3)]
    assert "Sale of existing property" in deps and any("Husband" in d for d in deps)
    assert r["Suggested_WhatsApp"].startswith("Hi Riya,")
    assert verify([r], df) == []


# ---------------------------------------------------------------- whole workbook invariants
@pytest.fixture(scope="module")
def workbook():
    df = load(WORKBOOK)
    return df, process(df)


def test_all_leads_processed_with_valid_values(workbook):
    df, res = workbook
    assert sorted(r["Lead_ID"] for r in res) == sorted(df.Lead_ID)
    for r in res:
        assert r["Lead_Temperature"] in ("Hot", "Warm", "Cold")
        assert 0 <= r["Buying_Probability_0_100"] <= 100 and 0 <= r["Confidence_0_100"] <= 100
        assert r["Purpose"] in ("Investment", "End Use", NA)
        assert "nan" not in " ".join(str(v) for v in r.values()).split()


def test_every_value_has_source_and_evidence(workbook):
    df, res = workbook
    for r in res:
        for k in FIELDS:
            if r[k] != NA:
                assert r[f"{k}_Source"] != "None" and r[f"{k}_Evidence"] != NA, (r["Lead_ID"], k)
    assert verify(res, df) == []


def test_temperature_matches_score_bands(workbook):
    _, res = workbook
    for r in res:
        p, t = r["Buying_Probability_0_100"], r["Lead_Temperature"]
        assert (t == "Hot" and p >= 70) or (t == "Warm" and 40 <= p <= 69) or (t == "Cold" and p < 40), r["Lead_ID"]


def test_original_workbook_not_modified(workbook):
    import hashlib
    before = hashlib.md5(open(WORKBOOK, "rb").read()).hexdigest()
    process(load(WORKBOOK))
    assert hashlib.md5(open(WORKBOOK, "rb").read()).hexdigest() == before
