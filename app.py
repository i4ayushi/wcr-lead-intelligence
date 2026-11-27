"""Streamlit app: upload the lead workbook -> processed sales intelligence.
Run:  streamlit run app.py
"""
import io
import pandas as pd
import streamlit as st
import importlib
import lead_engine as _engine
importlib.reload(_engine)  # after a redeploy, never keep a stale cached copy of the engine in memory
from lead_engine import process, verify, FIELDS
from app_loader import load

st.set_page_config(page_title="WCR Lead Intelligence", layout="wide")
st.title("White Collar Realty - Lead Intelligence")
st.caption("Version 2 - corrected timeline scoring, conflict/dependency handling and evidence validation.")
st.caption("Rule-based, explainable extraction. Nothing is guessed: missing facts show 'Not Available', "
           "and every result carries the remark sentence it came from.")


up = st.file_uploader("Upload WCR_AI_Intern_Practical_Candidate_Pack.xlsx", type=["xlsx"])
import os
src = up or os.path.join(os.path.dirname(os.path.abspath(__file__)), "WCR_AI_Intern_Practical_Candidate_Pack.xlsx")
try:
    df = load(src)
except FileNotFoundError:
    st.info("Upload the workbook to start.")
    st.stop()

results = process(df)
out = pd.DataFrame(results)
problems = verify(results, df)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Leads", len(out))
c2.metric("Hot", int((out.Lead_Temperature == "Hot").sum()))
c3.metric("Warm", int((out.Lead_Temperature == "Warm").sum()))
c4.metric("Cold", int((out.Lead_Temperature == "Cold").sum()))
if problems:
    st.error(f"Evidence check failed for: {problems}")
else:
    st.success("Evidence check passed: every field has a source (client remark or CRM column) and its evidence exists in that source; every WhatsApp message passed validation.")

# Filters (Bonus 3)
f1, f2 = st.columns(2)
temps = f1.multiselect("Temperature", ["Hot", "Warm", "Cold"], ["Hot", "Warm", "Cold"])
markets = f2.multiselect("Market", sorted(out.Market.dropna().unique()), sorted(out.Market.dropna().unique()))
view = out[out.Lead_Temperature.isin(temps) & out.Market.isin(markets)]

from urllib.parse import quote
from lead_engine import norm_phone


def wa_link(lead_id, msg):
    """wa.me link with the suggested message pre-filled. It only opens WhatsApp; nothing is sent automatically."""
    phone = df.loc[df.Lead_ID == lead_id, "Phone"].iloc[0]
    if msg.startswith("(No message"):
        return None
    return f"https://wa.me/91{norm_phone(phone)}?text={quote(msg)}"


out["WhatsApp_Link"] = [wa_link(i, m) for i, m in zip(out.Lead_ID, out.Suggested_WhatsApp)]
view = out[out.Lead_Temperature.isin(temps) & out.Market.isin(markets)]
link_cfg = {"WhatsApp_Link": st.column_config.LinkColumn("WhatsApp", display_text="Open chat")}

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(["Priority View", "Full Output", "Lead Detail",
                                              "Duplicates & Conflicts", "Test a New Remark", "Before vs After (v1 -> v2)"])

with tab1:
    st.caption("Highest priority first (by Buying Probability, then Confidence). "
               "'Score_Explanation' shows exactly why each score was given.")
    pv = view.sort_values(["Buying_Probability_0_100", "Confidence_0_100"], ascending=False).copy()
    pv.insert(0, "Rank", range(1, len(pv) + 1))
    st.dataframe(pv[["Rank", "Lead_ID", "Client_Name", "Lead_Temperature", "Buying_Probability_0_100",
                     "Temperature_Rule", "Score_Explanation", "Next_Action", "WhatsApp_Link"]],
                 hide_index=True, use_container_width=True, column_config=link_cfg)

with tab2:
    st.dataframe(view, hide_index=True, use_container_width=True, column_config=link_cfg)

with tab3:
    lid = st.selectbox("Lead", out.Lead_ID)
    r = out[out.Lead_ID == lid].iloc[0]
    raw = df[df.Lead_ID == lid].iloc[0]
    st.markdown(f"**Previous remark:** {raw.Previous_Remarks}")
    st.markdown(f"**Latest remark:** {raw.Latest_Remarks}")
    st.markdown("**Every field with its source and evidence**")
    st.table(pd.DataFrame([{"Field": k, "Value": r[k], "Source": r[f"{k}_Source"],
                            "Evidence": r[f"{k}_Evidence"], "Confidence": r[f"{k}_Confidence"]} for k in FIELDS]))
    c1, c2, c3 = st.columns(3)
    c1.metric("Temperature", r.Lead_Temperature)
    c2.metric("Buying probability", r.Buying_Probability_0_100)
    c3.metric("Confidence", r.Confidence_0_100)
    st.info("Why this score: " + r.Score_Explanation + "  |  " + r.Temperature_Rule)
    st.write(f"**Timeline type:** {r.Timeline_Type}  |  **Previous timeline:** {r.Previous_Timeline}  |  "
             f"**Previous budget:** {r.Previous_Budget}")
    st.write("**Dependencies:**", [r[f"Dependency_{i}"] for i in (1, 2, 3) if r[f"Dependency_{i}"] != "Not Available"] or "None")
    st.write("**Conflict flags:**", r.Conflict_Flags)
    st.write("**Next action:**", r.Next_Action)
    st.success("WhatsApp: " + r.Suggested_WhatsApp)
    st.caption("WhatsApp check: " + r.WhatsApp_Check)
    if r.WhatsApp_Link:
        st.link_button("Open this message in WhatsApp (review before sending)", r.WhatsApp_Link)

with tab4:
    st.dataframe(out[(out.Duplicate_Of != "None") | (out.Conflict_Flags != "None")]
                 [["Lead_ID", "Client_Name", "Previous_Budget", "Budget", "Previous_Timeline", "Timeline",
                   "Duplicate_Of", "Conflict_Flags"]],
                 hide_index=True, use_container_width=True)

with tab5:
    st.write("Type any new remark to see how the same rules handle text they have not seen before.")
    a, b = st.columns(2)
    t_name = a.text_input("Client name", "Test Client")
    t_market = b.text_input("Market", "Gurugram")
    t_prev = st.text_area("Previous remark", "Budget around ₹4 Cr. End use.")
    t_latest = st.text_area("Latest remark",
                            "Budget is now up to ₹5 Cr. Site visit confirmed on Saturday at 11 AM. "
                            "Wants to buy within 2 months. Asked for payment plan.")
    t_rec_budget = a.text_input("Recorded budget (optional)", "")
    t_rec_project = b.text_input("Recorded project (optional)", "")
    if st.button("Analyse remark", type="primary"):
        test_df = pd.DataFrame([{
            "Lead_ID": "TEST", "Client_Name": t_name, "Phone": "", "Market": t_market or None,
            "Last_Contact_Date": None, "Current_Status": "", "Recorded_Project": t_rec_project or None,
            "Recorded_Budget": t_rec_budget or None, "Previous_Remarks": t_prev or None,
            "Latest_Remarks": t_latest or None}])
        tr = process(test_df)[0]
        bad = verify([tr], test_df)
        m1, m2, m3 = st.columns(3)
        m1.metric("Temperature", tr["Lead_Temperature"])
        m2.metric("Buying probability", tr["Buying_Probability_0_100"])
        m3.metric("Confidence", tr["Confidence_0_100"])
        st.table(pd.DataFrame({"Field": list(tr.keys()), "Value": [str(v) for v in tr.values()]})
                 .query("Field not in ['Lead_ID','Client_Name','Market','Duplicate_Of']"))
        if bad:
            st.error(f"Evidence check failed: {bad}")
        else:
            st.success("Evidence check passed for this remark.")

from export import frames, workbook_bytes

st.subheader("Download processed results")
st.caption("XLSX has 4 sheets: All_Leads_Results, Priority_List, Duplicates_Conflicts, Scoring_Rules. "
           "The original workbook is only read, never modified.")
st.download_button("Download XLSX", workbook_bytes(results), "WCR_Processed_Results.xlsx")
st.download_button("Download CSV", frames(results)[0].to_csv(index=False).encode("utf-8-sig"),
                   "WCR_Processed_Results.csv")

with tab6:
    from demo_before_after import CASES, compare
    st.write("Runs the same lead through the original engine (v1, kept in legacy_v1/) and the corrected "
             "engine (v2). Edit the remarks to try any new lead - nothing is hard-coded.")
    case = st.selectbox("Start from", list(CASES))
    d_prev = st.text_area("Previous remark ", CASES[case][0], key=f"p_{case}")
    d_latest = st.text_area("Latest remark ", CASES[case][1], key=f"l_{case}")
    d_name = st.text_input("Client name ", "Riya Sharma" if "New" in case else "Test Client", key=f"n_{case}")
    table, bad = compare(d_prev, d_latest, d_name)
    st.table(table)
    if bad:
        st.error(f"v2 evidence check failed: {bad}")
    else:
        st.success("v2 evidence check passed for this lead.")
