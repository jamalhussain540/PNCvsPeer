"""Step 1: download the raw data. RUN THIS ON YOUR OWN COMPUTER.

It needs internet access to api.fdic.gov and fred.stlouisfed.org. No API key.
It only reads public data and writes four kinds of files into data/raw/:

    fdic_financials.csv      quarterly financials for the 9 banks
    fdic_institutions.csv    bank names (for labels)
    fred_FEDFUNDS.csv, fred_DGS2.csv, fred_DGS10.csv, fred_UNRATE.csv

Usage:
    python 01_download_data.py
    python 01_download_data.py --out data/raw

If a download fails the script prints the exact web address, so you can open it
in Chrome and save the page by hand (see DATA_NOTES.md, "Manual fallback").
"""
import argparse
import csv
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (BANKS, END_REPDTE, FDIC_FIELDS, FRED_SERIES, FRED_START,
                    START_REPDTE)

FDIC_BASE = "https://api.fdic.gov/banks"
HEADERS = {"User-Agent": "Mozilla/5.0 (personal research project: PNC vs Peers)"}


def make_url(endpoint, filters, fields, limit=10000, offset=0,
             sort_by=None, sort_order="ASC"):
    params = {"filters": filters, "fields": ",".join(fields),
              "limit": limit, "offset": offset}
    if sort_by:
        params["sort_by"] = sort_by
        params["sort_order"] = sort_order
    return f"{FDIC_BASE}/{endpoint}?" + urllib.parse.urlencode(
        params, quote_via=urllib.parse.quote)


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def cert_filter():
    return "CERT:(" + " OR ".join(str(c) for c in BANKS) + ")"


def download_financials(out_dir):
    filters = f"{cert_filter()} AND REPDTE:[{START_REPDTE} TO {END_REPDTE}]"
    rows, offset, total = [], 0, None
    while total is None or offset < total:
        url = make_url("financials", filters, FDIC_FIELDS, limit=10000,
                       offset=offset, sort_by="REPDTE")
        obj = json.loads(fetch(url))
        total = obj["meta"]["total"]
        batch = [r["data"] for r in obj["data"]]
        if not batch:
            break
        rows.extend(batch)
        offset += len(batch)
    if len(rows) != total:
        raise RuntimeError(f"expected {total} rows, got {len(rows)}")
    path = out_dir / "fdic_financials.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FDIC_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FDIC_FIELDS})
    return path, len(rows), url


def download_institutions(out_dir):
    fields = ["CERT", "NAME", "STALP", "ACTIVE"]
    url = make_url("institutions", cert_filter(), fields, limit=100)
    obj = json.loads(fetch(url))
    rows = [r["data"] for r in obj["data"]]
    path = out_dir / "fdic_institutions.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return path, len(rows), url


def fred_url(series_id):
    return ("https://fred.stlouisfed.org/graph/fredgraph.csv?id="
            f"{series_id}&cosd={FRED_START}")


def download_fred(out_dir, series_id):
    url = fred_url(series_id)
    text = fetch(url)
    first = text.splitlines()[0] if text else ""
    if series_id not in first:
        raise RuntimeError(f"unexpected header from FRED: {first[:80]!r}")
    path = out_dir / f"fred_{series_id}.csv"
    path.write_text(text, encoding="utf-8")
    return path, max(len(text.splitlines()) - 1, 0), url


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/raw")
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs = [("FDIC financials", lambda: download_financials(out_dir)),
            ("FDIC bank names", lambda: download_institutions(out_dir))]
    for sid in FRED_SERIES:
        jobs.append((f"FRED {sid}", lambda sid=sid: download_fred(out_dir, sid)))

    failed = 0
    for label, job in jobs:
        try:
            path, n, url = job()
            print(f"OK    {label:16s} {n:6d} rows -> {path}")
        except (urllib.error.URLError, RuntimeError, ValueError, KeyError,
                OSError) as e:
            failed += 1
            print(f"FAIL  {label:16s} {type(e).__name__}: {e}")
    if failed:
        print(f"\n{failed} download(s) failed. See DATA_NOTES.md, section "
              "'Manual fallback', for the web addresses to open in Chrome.")
        sys.exit(1)
    print("\nAll downloads finished. Next: python 02_load_and_check.py")


if __name__ == "__main__":
    main()
