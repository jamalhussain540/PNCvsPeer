"""End-to-end test of 01_download_data.py and 02_load_and_check.py with a FAKE
FDIC/FRED server (no network). Run:  python3 -I tests/test_pipeline.py

The fake server answers in the same JSON shape the real API returned on
2026-12-11 and serves small pages, so the paging loop is exercised too.
All data here is synthetic and TEST ONLY.
"""
import importlib.util
import json
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from bankpanel import read_fdic
from config import BANKS, END_REPDTE, FDIC_FIELDS, START_REPDTE
from test_bankpanel import synth_macro, synth_raw

PASSED, FAILED = [], []


def check(name, cond, detail=""):
    (PASSED if cond else FAILED).append(name)
    print(("ok    " if cond else "FAIL  ") + name + (f"  [{detail}]" if detail and not cond else ""))


def load_script(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def api_records(raw):
    """Convert the synthetic frame to API-style records (upper-case keys)."""
    recs = []
    for r in raw.to_dict("records"):
        d = {"CERT": int(r["cert"]), "REPDTE": r["repdte"].strftime("%Y%m%d")}
        for k, v in r.items():
            if k in ("cert", "repdte"):
                continue
            key = {"nii_ytd": "NIM", "nimy_rep": "NIMY", "ncor_rep": "NTLNLSR"}.get(k, k.upper())
            d[key] = None if pd.isna(v) else float(v)
        recs.append(d)
    return recs


def main():
    dl = load_script("dl", "01_download_data.py")
    raw = synth_raw()
    recs = api_records(raw)

    # 1. the URL the script builds decodes to the filter we verified in Chrome
    url = dl.make_url("financials", f"{dl.cert_filter()} AND REPDTE:[{START_REPDTE} TO {END_REPDTE}]",
                      FDIC_FIELDS, sort_by="REPDTE")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    check("url: base and endpoint", url.startswith("https://api.fdic.gov/banks/financials?"))
    check("url: filter text matches the one verified live",
          q["filters"][0] == "CERT:(6384 OR 6548 OR 9846 OR 6672 OR 57957 OR 12368 OR 17534 OR 588 OR 6560)"
                             " AND REPDTE:[20091231 TO 20261231]", q["filters"][0])
    check("url: 20 fields requested", len(q["fields"][0].split(",")) == 20)

    # 2. fake server with small pages
    calls = []

    def fake_fetch(u, timeout=60):
        calls.append(u)
        parsed = urllib.parse.urlparse(u)
        p = urllib.parse.parse_qs(parsed.query)
        off, lim = int(p["offset"][0]), int(p["limit"][0])
        if parsed.path.endswith("/institutions"):
            data = [{"data": {"CERT": c, "NAME": v[1], "STALP": "XX", "ACTIVE": 1}}
                    for c, v in BANKS.items()]
            return json.dumps({"meta": {"total": len(data)}, "data": data})
        if parsed.path.endswith("/financials"):
            page = recs[off: off + min(lim, 250)]
            return json.dumps({"meta": {"total": len(recs)},
                               "data": [{"data": r, "score": 0} for r in page]})
        raise AssertionError(u)

    dl.fetch = fake_fetch
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out = tmp / "raw"
        out.mkdir()
        path, n, _ = dl.download_financials(out)
        check("download: all 612 rows collected across pages", n == 612, str(n))
        check("download: needed several pages", len([c for c in calls if "financials" in c]) == 3,
              str(len(calls)))
        _, n_inst, _ = dl.download_institutions(out)
        check("download: 9 institutions", n_inst == 9)

        back = read_fdic(path)
        cols = ["asset", "intinc", "eintexp", "nii_ytd", "ntlnls", "eq"]
        a = raw.sort_values(["cert", "repdte"]).reset_index(drop=True)
        check("csv round trip keeps every number",
              np.allclose(a[cols].to_numpy(float), back[cols].to_numpy(float), rtol=1e-12)
              and (a["cert"].to_numpy() == back["cert"].to_numpy()).all()
              and (a["repdte"].to_numpy() == back["repdte"].to_numpy()).all())

        # 3. FRED files as the downloader would write them, then the CLI
        synth_macro(out)
        r = subprocess.run([sys.executable, str(ROOT / "02_load_and_check.py"),
                            "--fdic", str(path), "--fred-dir", str(out),
                            "--out", str(tmp / "results")],
                           capture_output=True, text=True, timeout=300)
        check("cli: exit code 0 on clean data", r.returncode == 0, r.stdout[-400:] + r.stderr[-400:])
        rep = (tmp / "results" / "data_checks.txt")
        check("cli: report written with 0 FAIL", rep.exists() and "0 FAIL" in rep.read_text())
        pq = pd.read_csv(tmp / "results" / "panel_quarterly.csv")
        check("cli: panel csv has 612 rows", len(pq) == 612, str(len(pq)))
        mq = pd.read_csv(tmp / "results" / "macro_quarterly.csv")
        check("cli: macro csv has the term spread", "term_spread" in mq.columns)

        # 4. CLI fails loudly on broken data and on a missing macro file
        bad = back.copy()
        bad.loc[bad.index[10], "nii_ytd"] *= 2
        badcsv = tmp / "bad.csv"
        out_df = bad.copy()
        out_df["REPDTE"] = out_df["repdte"].dt.strftime("%Y%m%d")
        out_df = out_df.drop(columns="repdte").rename(columns={
            "nii_ytd": "NIM", "nimy_rep": "NIMY", "ncor_rep": "NTLNLSR"})
        out_df.columns = [c.upper() for c in out_df.columns]
        out_df.to_csv(badcsv, index=False)
        r = subprocess.run([sys.executable, str(ROOT / "02_load_and_check.py"),
                            "--fdic", str(badcsv), "--fred-dir", str(out),
                            "--out", str(tmp / "results_bad")],
                           capture_output=True, text=True, timeout=300)
        check("cli: exit code 1 when a check FAILs", r.returncode == 1, str(r.returncode))
        (out / "fred_UNRATE.csv").unlink()
        r = subprocess.run([sys.executable, str(ROOT / "02_load_and_check.py"),
                            "--fdic", str(path), "--fred-dir", str(out),
                            "--out", str(tmp / "results_nofred")],
                           capture_output=True, text=True, timeout=300)
        check("cli: exit code 2 when a FRED file is missing", r.returncode == 2, str(r.returncode))

    print(f"\n{len(PASSED)} passed, {len(FAILED)} failed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
