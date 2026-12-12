"""Shared settings for the PNC vs Peers project.

Everything about WHICH banks, WHICH fields and WHICH dates lives here, so the
download script, the loader and the tests all agree.

Facts in this file were checked against the live FDIC BankFind API on
2026-12-11 (bank IDs and names from the /institutions endpoint, field names and
units from the /financials endpoint). See DATA_NOTES.md.
"""

# FDIC certificate number -> (short name, official name)
BANKS = {
    6384: ("PNC", "PNC Bank, National Association"),
    6548: ("USB", "U.S. Bank National Association"),
    9846: ("TFC", "Truist Bank"),
    6672: ("FITB", "Fifth Third Bank, National Association"),
    57957: ("CFG", "Citizens Bank, National Association"),
    12368: ("RF", "Regions Bank"),
    17534: ("KEY", "KeyBank National Association"),
    588: ("MTB", "Manufacturers and Traders Trust Company"),
    6560: ("HBAN", "The Huntington National Bank"),
}

# One quarter before the first analysis quarter, so 2010Q1 has a prior balance
# to average against. Data ends at the latest quarter FDIC has published.
START_REPDTE = "20091231"
END_REPDTE = "20261231"

# Every field below was returned by the live API for PNC (CERT 6384).
# All dollar amounts are in THOUSANDS of dollars.
FDIC_FIELDS = [
    "CERT", "REPDTE",
    "ASSET",      # total assets (balance, end of quarter)
    "ERNAST",     # earning assets (balance)
    "LNLSNET",    # net loans and leases (balance, after allowance)
    "LNATRES",    # loan loss allowance (balance)
    "NCLNLS",     # noncurrent loans and leases (balance)
    "DEP",        # total deposits (balance)
    "DEPDOM",     # domestic deposits (balance)
    "DEPIDOM",    # interest-bearing domestic deposits (balance)
    "DEPNIDOM",   # noninterest-bearing domestic deposits (balance)
    "INTINC",     # total interest income, YEAR-TO-DATE
    "EINTEXP",    # total interest expense, YEAR-TO-DATE
    "EDEP",       # interest expense on deposits, YEAR-TO-DATE
    "NIM",        # NET INTEREST INCOME in dollars (NOT the margin), YEAR-TO-DATE
    "NIMY",       # net interest margin in percent, annualized, year-to-date basis
    "NTLNLS",     # net charge-offs on loans and leases, YEAR-TO-DATE
    "NTLNLSR",    # net charge-off rate in percent, annualized, year-to-date basis
    "NETINC",     # net income, YEAR-TO-DATE
    "EQ",         # total equity capital (balance)
]

# Fields the loader needs in every row (after renaming, lower case).
REQUIRED_FIELDS = [
    "asset", "ernast", "lnlsnet", "lnatres", "nclnls", "dep", "depdom",
    "depidom", "depnidom", "intinc", "eintexp", "edep", "nii_ytd", "ntlnls",
    "netinc", "eq",
]

# Fields that run as year-to-date totals and must be de-cumulated.
YTD_FIELDS = ["intinc", "eintexp", "edep", "nii_ytd", "ntlnls", "netinc"]

# FRED series (public CSV, no key). frequency tells the checker how many
# observations a full quarter should have.
FRED_SERIES = {
    "FEDFUNDS": "monthly",   # effective federal funds rate, percent
    "DGS2": "daily",         # 2-year Treasury yield, percent
    "DGS10": "daily",        # 10-year Treasury yield, percent
    "UNRATE": "monthly",     # unemployment rate, percent
}
FRED_START = "2009-01-01"
