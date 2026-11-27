"""Streamlit app: upload the lead workbook -> processed sales intelligence.
Run:  streamlit run app.py
"""
import io
import pandas as pd
import streamlit as st
from lead_engine import process, verify
from app_loader import load

st.set_page_config(page_title="WCR Lead Intelligence", layout="wide")
st.title("White Collar Realty - Lead Intelligence")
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
    st.success("Evidence check passed: every quoted evidence exists in the source remarks.")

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

tab1, tab2, tab3, tab4, tab5 = st.tabs(["Priority View", "Full Output", "Lead Detail",
                                        "Duplicates & Conflicts", "Test a New Remark"])

with tab1:
    st.caption("Highest priority first (by Buying Probability, then Confidence). "
               "'Score_Explanation' shows exactly why each score was given.")
    pv = view.sort_values(["Buying_Probability_0_100", "Confidence_0_100"], ascending=False).copy()
    pv.insert(0, "Rank", range(1, len(pv) + 1))
    st.dataframe(pv[["Rank", "Lead_ID", "Client_Name", "Lead_Temperature", "Buying_Probability_0_100",
                     "Score_Explanation", "Next_Action", "WhatsApp_Link"]],
                 hide_index=True, use_container_width=True, column_config=link_cfg)

with tab2:
    st.dataframe(view, hide_index=True, use_container_width=True, column_config=link_cfg)

with tab3:
    lid = st.selectbox("Lead", out.Lead_ID)
    r = out[out.Lead_ID == lid].iloc[0]
    raw = df[df.Lead_ID == lid].iloc[0]
    st.markdown(f"**Previous remark:** {raw.Previous_Remarks}")
    st.markdown(f"**Latest remark:** {raw.Latest_Remarks}")
    for k in ["Budget", "Timeline", "Purpose", "Projects_Discussed", "Location_Preference",
              "Site_Visit_Status", "Objection_or_Dependency", "Next_Action", "Lead_Temperature",
              "Buying_Probability_0_100", "Confidence_0_100", "Field_Confidence"]:
        st.write(f"**{k}:** {r[k]}")
    st.info("Why this score: " + r.Score_Explanation)
    st.write("**Evidence:**", r.Evidence)
    st.write("**Conflicts:**", r.Conflicts_Flagged)
    st.success("WhatsApp: " + r.Suggested_WhatsApp)
    if r.WhatsApp_Link:
        st.link_button("Open this message in WhatsApp (review before sending)", r.WhatsApp_Link)

with tab4:
    st.dataframe(out[(out.Duplicate_Of != "None") | (out.Conflicts_Flagged != "None")]
                 [["Lead_ID", "Client_Name", "Duplicate_Of", "Conflicts_Flagged"]],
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
