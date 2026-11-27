"""No-UI batch run: python run_batch.py [workbook.xlsx]
Writes WCR_Processed_Results.xlsx (All_Leads_Results, Priority_List, Duplicates_Conflicts, Scoring_Rules)
and WCR_Processed_Results.csv. The input workbook is only read, never modified."""
import sys
from app_loader import load
from lead_engine import process, verify
from export import frames, workbook_bytes

path = sys.argv[1] if len(sys.argv) > 1 else "WCR_AI_Intern_Practical_Candidate_Pack.xlsx"
df = load(path)
res = process(df)
open("WCR_Processed_Results.xlsx", "wb").write(workbook_bytes(res))
frames(res)[0].to_csv("WCR_Processed_Results.csv", index=False, encoding="utf-8-sig")
print(f"{len(res)} leads processed | evidence problems: {verify(res, df)}")
