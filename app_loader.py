import pandas as pd


def load(file):
    df = pd.read_excel(file, sheet_name="Lead_Data", dtype=str)
    df = df.astype(object).where(pd.notna(df), None)
    df = df.replace({"nan": None, "": None})
    d = pd.to_datetime(df["Last_Contact_Date"], errors="coerce")
    df["Last_Contact_Date"] = [None if pd.isna(x) else x.to_pydatetime() for x in d]
    return df
