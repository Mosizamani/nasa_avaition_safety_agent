# Databricks notebook source
# MAGIC %md
# MAGIC # 06 – Reference Docs: Download the "solutions" corpus
# MAGIC
# MAGIC Downloads the official FAA documents the agent will use to suggest corrective actions, alongside the ASRS incident reports.
# MAGIC
# MAGIC | Source | What | How |
# MAGIC |---|---|---|
# MAGIC | AMT Handbooks | FAA-H-8083-30B (General), -31B (Airframe), -32B (Powerplant) | Direct PDF from faa.gov |
# MAGIC | Advisory Circulars | Maintenance, inspection, human factors and operations ACs (list below) | faa.gov AC search, then PDF |
# MAGIC | Airworthiness Directives | AD final rules (14 CFR Part 39) | Federal Register API (free, no key) |
# MAGIC | 14 CFR | Parts 1, 5, 21, 23, 25, 33, 39, 43, 65, 91, 119, 121, 135, 145 | eCFR API (XML) |
# MAGIC
# MAGIC **Output**
# MAGIC - Files: `/Volumes/main/asrs/reference_docs/{handbooks, advisory_circulars, airworthiness_directives, cfr}/`
# MAGIC - Catalog table: `main.asrs.reference_doc_catalog` (one row per file: type, id, title, date, URL, path, status)
# MAGIC
# MAGIC **Compute:** use a classic cluster with outbound internet access. Serverless compute may block calls to outside sites if your workspace has network restrictions.
# MAGIC
# MAGIC Safe to re-run: files already downloaded are skipped.

# COMMAND ----------

# MAGIC %md ## 0. Settings

# COMMAND ----------

# DBTITLE 1,Configure download scope
CATALOG = "main"
SCHEMA = "asrs"
VOLUME = "reference_docs"

# Airworthiness Directives: which years to pull (each year is roughly 400–700 final-rule ADs)
AD_START_YEAR = 2000
AD_END_YEAR = 2026
# Only the top reported aircraft families in main.asrs.report_documents (derived 2026-12-15).
# Canonical Federal Register terms plus ASRS shorthand keep the corpus focused instead of pulling every AD.
AD_TITLE_FILTER = [
    "Boeing 737", "B737", "Boeing 757", "B757", "Boeing 767", "B767", "Boeing 777", "B777",
    "Airbus A320", "A320", "Airbus A319", "A319", "MD-80",
]
AD_SAVE_PDF = False  # text is enough for RAG; set True to also store the official PDF

# 14 CFR parts to pull
CFR_PARTS = ["1", "5", "21", "23", "25", "33", "39", "43", "65", "91", "119", "121", "135", "145"]

# Advisory Circulars: base number (no revision letter). The script finds the current active revision.
ADVISORY_CIRCULARS = {
    # Maintenance and inspection
    "43.13-1": "Acceptable Methods, Techniques, and Practices – Aircraft Inspection and Repair",
    "43.13-2": "Acceptable Methods, Techniques, and Practices – Aircraft Alterations",
    "43-9":    "Maintenance Records",
    "43.9-1":  "Instructions for Completion of FAA Form 337",
    "43-4":    "Corrosion Control for Aircraft",
    "43-206":  "Corrosion on Avionics Equipment",
    "43-11":   "Reciprocating Engine Overhaul Terminology and Standards",
    "39-7":    "Airworthiness Directives",
    "20-106":  "Aircraft Inspection for the General Aviation Aircraft Owner",
    "20-97":   "Aircraft Tire Maintenance and Operational Practices",
    "91-59":   "Inspection and Care of GA Aircraft Exhaust Systems",
    "91-26":   "Maintenance and Handling of Air-Driven Gyroscopic Instruments",
    "120-16":  "Air Carrier Maintenance Programs",
    "120-79":  "Continuing Analysis and Surveillance System (CASS)",
    "120-72":  "Maintenance Resource Management Training",
    "135-10":  "Approved Aircraft Inspection Program",
    "145-9":   "Guide for Developing and Evaluating Repair Station and Quality Control Manuals",
    "65-30":   "Overview of the Aviation Maintenance Profession",
    # Safety programs and reporting
    "00-46":   "Aviation Safety Reporting Program (ASRS)",
    "120-66":  "Aviation Safety Action Program (ASAP)",
    "120-92":  "Safety Management Systems for Aviation Service Providers",
    "120-90":  "Line Operations Safety Audits",
    # Flight operations and human factors
    "120-51":  "Crew Resource Management Training",
    "120-71":  "Standard Operating Procedures and Pilot Monitoring Duties",
    "120-74":  "Flightcrew Procedures During Taxi Operations",
    "91-73":   "Parts 91 and 135 Single Pilot Procedures During Taxi Operations",
    "00-6":    "Aviation Weather",
    "00-45":   "Aviation Weather Services",
    "91-74":   "Pilot Guide: Flight in Icing Conditions",
    "120-60":  "Ground Deicing and Anti-icing Program",
    "90-48":   "Pilots' Role in Collision Avoidance",
    "91-79":   "Mitigating the Risks of a Runway Overrun Upon Landing",
}

AMT_HANDBOOKS = []  # Already in the volume from 05_reference_docs (amt_handbook_general, amt_handbook_airframe, amt_handbook_powerplant — FAA-H-8083-30B/-31B/-32B). Do not re-download.

# COMMAND ----------

# MAGIC %md ## 1. Setup: volume, folders, HTTP session

# COMMAND ----------

import os, re, time, json
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.{SCHEMA}.{VOLUME}")

BASE = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}"
DIRS = {k: f"{BASE}/{k}" for k in ["handbooks", "advisory_circulars", "airworthiness_directives", "cfr"]}
for d in DIRS.values():
    os.makedirs(d, exist_ok=True)

session = requests.Session()
session.headers.update({
    # Some government sites reject the default python user agent
    "User-Agent": "Mozilla/5.0 (research project: NASA ASRS aviation safety agent)",
})
session.mount("https://", HTTPAdapter(max_retries=Retry(
    total=5, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504])))

catalog_rows = []  # collected here, written to Delta at the end

def now():
    return datetime.now(timezone.utc).isoformat()

def record(doc_type, doc_id, title, version, url, path, status, note=""):
    catalog_rows.append(dict(doc_type=doc_type, doc_id=doc_id, title=title, version_or_date=version,
                             source_url=url, local_path=path, status=status, note=note, downloaded_at=now()))

def download(url, path, min_bytes=1000):
    """Stream a file to the volume. Skips if it already exists. Returns status string."""
    if os.path.exists(path) and os.path.getsize(path) > min_bytes:
        return "exists"
    tmp = path + ".part"
    with session.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    if os.path.getsize(tmp) < min_bytes:
        os.remove(tmp)
        raise ValueError("file too small – probably an error page")
    os.replace(tmp, path)
    return "downloaded"

def safe_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")

# COMMAND ----------

# MAGIC %md ## 2. AMT Handbooks (large files: ~90–205 MB each)

# COMMAND ----------

for doc_id, title, year, url in AMT_HANDBOOKS:
    path = f"{DIRS['handbooks']}/{doc_id}.pdf"
    try:
        status = download(url, path)
        print(f"{status:10s} {doc_id}")
        record("handbook", doc_id, title, year, url, path, status)
    except Exception as e:
        print(f"FAILED     {doc_id}: {e}")
        record("handbook", doc_id, title, year, url, path, "failed", str(e))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Advisory Circulars
# MAGIC For each base number: search the FAA AC library, pick the current revision (e.g. `00-46` → `00-46F`), open its page and download the PDF(s).

# COMMAND ----------

# DBTITLE 1,Download advisory circulars
AC_ROOT = "https://www.faa.gov/regulations_policies/advisory_circulars/index.cfm/go/"

def find_ac(base):
    """Return (full_number, title, info_url) for the matching AC, preferring the latest revision letter."""
    r = session.get(AC_ROOT + "document.list/", params={"q": base}, timeout=60)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    pattern = re.compile(rf"^{re.escape(base)}[A-Z]{{0,2}}$")
    matches = []
    for tr in soup.find_all("tr"):
        cells = tr.find_all("td")
        link = tr.find("a", href=re.compile(r"document\.information/documentID/\d+"))
        if not cells or not link:
            continue
        number = cells[0].get_text(" ", strip=True)
        if pattern.match(number):
            title = cells[1].get_text(" ", strip=True)[:200] if len(cells) > 1 else ""
            status = " ".join(c.get_text(" ", strip=True) for c in cells[2:3])
            matches.append((number, title, urljoin(r.url, link["href"]), status))
    if not matches:
        return None
    active = [m for m in matches if "Active" in m[3]] or matches
    active.sort(key=lambda m: m[0])  # later revision letters sort last
    number, title, info_url, ac_status = active[-1]
    return number, title, info_url, ac_status

def ac_pdf_links(info_url):
    r = session.get(info_url, timeout=60)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    links = [urljoin(r.url, a["href"]) for a in soup.find_all("a", href=True)
             if a["href"].lower().split("?")[0].endswith(".pdf")]
    return list(dict.fromkeys(links))  # unique, keep order

for base, expected_title in ADVISORY_CIRCULARS.items():
    try:
        found = find_ac(base)
        if not found:
            print(f"NOT FOUND  AC {base} ({expected_title})")
            record("advisory_circular", f"AC {base}", expected_title, "", "", "", "not_found")
            continue
        number, title, info_url, ac_status = found
        pdfs = ac_pdf_links(info_url)
        if not pdfs:
            print(f"NO PDF     AC {number} – check {info_url}")
            record("advisory_circular", f"AC {number}", title, number, info_url, "", "no_pdf" if "Cancelled" not in ac_status else "cancelled", f"FAA status: {ac_status or 'unknown'}")
            continue
        doc_status = "cancelled" if "Cancelled" in ac_status else "active"
        for i, pdf_url in enumerate(pdfs):
            suffix = "" if i == 0 else f"_part{i+1}"
            path = f"{DIRS['advisory_circulars']}/AC_{safe_name(number)}{suffix}.pdf"
            status = download(pdf_url, path)
            print(f"{status:10s} AC {number}{suffix}  {title[:60]}")
            record("advisory_circular", f"AC {number}", title, number, pdf_url, path,
                   doc_status if doc_status == "cancelled" else status,
                   f"FAA status: {ac_status}" if doc_status == "cancelled" else "")
        time.sleep(1)  # be polite to faa.gov
    except Exception as e:
        print(f"FAILED     AC {base}: {e}")
        record("advisory_circular", f"AC {base}", expected_title, "", "", "", "failed", str(e))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Airworthiness Directives (Federal Register API)
# MAGIC Final-rule ADs under 14 CFR Part 39. Saved as plain text (best for search) plus a metadata JSON per AD.
# MAGIC The API returns at most 10,000 results per query, so we query one year at a time.

# COMMAND ----------

FR_API = "https://www.federalregister.gov/api/v1/documents.json"
FR_FIELDS = ["document_number", "title", "publication_date", "effective_on", "abstract",
             "pdf_url", "raw_text_url", "html_url", "docket_ids", "regulation_id_numbers"]

def fr_ads_for_year(year):
    params = [
        ("conditions[agencies][]", "federal-aviation-administration"),
        ("conditions[type][]", "RULE"),
        ("conditions[cfr][title]", "14"),
        ("conditions[cfr][part]", "39"),
        ("conditions[publication_date][gte]", f"{year}-01-01"),
        ("conditions[publication_date][lte]", f"{year}-12-31"),
        ("per_page", "1000"),
        ("order", "oldest"),
    ] + [("fields[]", f) for f in FR_FIELDS]
    url, results = FR_API, []
    while url:
        r = session.get(url, params=params if url == FR_API else None, timeout=120)
        r.raise_for_status()
        data = r.json()
        results.extend(data.get("results", []))
        url = data.get("next_page_url")
        time.sleep(0.5)
    return results

ad_count = 0
for year in range(AD_START_YEAR, AD_END_YEAR + 1):
    try:
        docs = fr_ads_for_year(year)
    except Exception as e:
        print(f"FAILED     AD year {year}: {e}")
        continue
    # Keep real ADs only (skip corrections/withdrawals unless you want them)
    docs = [d for d in docs if (d.get("title") or "").lower().startswith("airworthiness directives")]
    if AD_TITLE_FILTER:
        docs = [d for d in docs if any(k.lower() in d["title"].lower() for k in AD_TITLE_FILTER)]
    year_dir = f"{DIRS['airworthiness_directives']}/{year}"
    os.makedirs(year_dir, exist_ok=True)
    for d in docs:
        fr_num = d["document_number"]
        txt_path = f"{year_dir}/{fr_num}.txt"
        try:
            status = download(d["raw_text_url"], txt_path, min_bytes=200) if d.get("raw_text_url") else "no_text"
            with open(f"{year_dir}/{fr_num}.json", "w") as f:
                json.dump(d, f)
            if AD_SAVE_PDF and d.get("pdf_url"):
                download(d["pdf_url"], f"{year_dir}/{fr_num}.pdf")
            record("airworthiness_directive", f"FR {fr_num}", d["title"], d["publication_date"],
                   d.get("html_url", ""), txt_path, status)
            ad_count += 1
        except Exception as e:
            record("airworthiness_directive", f"FR {fr_num}", d.get("title", ""), d.get("publication_date", ""),
                   d.get("html_url", ""), txt_path, "failed", str(e))
        time.sleep(0.2)
    print(f"AD {year}: {len(docs)} documents")

print(f"Total ADs recorded: {ad_count}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. 14 CFR (eCFR API)
# MAGIC Downloads the current XML for each part. Sections are tagged `<DIV8 TYPE="SECTION" N="43.13">`, which makes section-level chunking easy in Phase 2.

# COMMAND ----------

ECFR = "https://www.ecfr.gov/api/versioner/v1"

titles = session.get(f"{ECFR}/titles.json", timeout=60).json()["titles"]
t14 = next(t for t in titles if t["number"] == 14)
cfr_date = t14["latest_issue_date"]
print("eCFR Title 14 current as of:", cfr_date)

for part in CFR_PARTS:
    url = f"{ECFR}/full/{cfr_date}/title-14.xml?part={part}"
    path = f"{DIRS['cfr']}/14CFR_part{part}_{cfr_date}.xml"
    try:
        status = download(url, path, min_bytes=500)
        print(f"{status:10s} 14 CFR Part {part}")
        record("cfr", f"14 CFR Part {part}", f"Title 14 Part {part}", cfr_date, url, path, status)
    except Exception as e:
        print(f"FAILED     14 CFR Part {part}: {e}")
        record("cfr", f"14 CFR Part {part}", f"Title 14 Part {part}", cfr_date, url, path, "failed", str(e))
    time.sleep(1)

# COMMAND ----------

# MAGIC %md ## 6. Save the catalog table and report

# COMMAND ----------

# DBTITLE 1,Persist catalog
import pandas as pd

# One-time migration: preserve the Phase 1 seed under the canonical Phase 2 schema.
legacy_columns = set(spark.table(f"{CATALOG}.{SCHEMA}.reference_doc_catalog").columns)
if "file_path" in legacy_columns:
    spark.table(f"{CATALOG}.{SCHEMA}.reference_doc_catalog").createOrReplaceTempView("legacy_reference_doc_catalog")
    spark.sql(f"""
    CREATE OR REPLACE TABLE {CATALOG}.{SCHEMA}.reference_doc_catalog AS
    SELECT
      doc_type,
      doc_id,
      title,
      coalesce(cast(doc_date AS string),
               CASE WHEN doc_id IN ('amt_handbook_general', 'amt_handbook_airframe', 'amt_handbook_powerplant')
                    THEN '2023' ELSE '' END) AS version_or_date,
      url AS source_url,
      coalesce(file_path, '') AS local_path,
      CASE
        WHEN status = 'cancelled' THEN 'cancelled'
        WHEN file_path IS NOT NULL THEN 'exists'
        ELSE 'reference-only'
      END AS status,
      coalesce(notes, '') AS note,
      coalesce(date_format(downloaded_at, "yyyy-MM-dd'T'HH:mm:ss.SSS'Z'"), '') AS downloaded_at
    FROM legacy_reference_doc_catalog
    """)
    print("Migrated legacy Phase 1 catalog to the canonical 06 schema")

cat_df = spark.createDataFrame(pd.DataFrame(catalog_rows).astype(str))
cat_df.createOrReplaceTempView("new_catalog")

spark.sql(f"""
CREATE TABLE IF NOT EXISTS {CATALOG}.{SCHEMA}.reference_doc_catalog (
  doc_type STRING, doc_id STRING, title STRING, version_or_date STRING, source_url STRING,
  local_path STRING, status STRING, note STRING, downloaded_at STRING)
COMMENT 'Reference documents (FAA handbooks, ACs, ADs, 14 CFR) for the aviation safety agent'
""")

# Upsert: one row per local file (or per doc_id when nothing was saved)
spark.sql(f"""
MERGE INTO {CATALOG}.{SCHEMA}.reference_doc_catalog t
USING new_catalog s
ON t.doc_id = s.doc_id AND t.local_path = s.local_path
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
""")

display(spark.sql(f"""
SELECT doc_type, status, COUNT(*) AS n
FROM {CATALOG}.{SCHEMA}.reference_doc_catalog
GROUP BY doc_type, status ORDER BY doc_type, status
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Anything that needs manual download
# MAGIC If a row below is `not_found`, `no_pdf` or `failed`, open https://drs.faa.gov, search the document, download the PDF and upload it to the matching folder in the volume.

# COMMAND ----------

display(spark.sql(f"""
SELECT doc_type, doc_id, title, source_url, status, note
FROM {CATALOG}.{SCHEMA}.reference_doc_catalog
WHERE status IN ('not_found', 'no_pdf', 'no_text', 'failed')
"""))

# COMMAND ----------

# DBTITLE 1,Record final download evidence

# Final-run evidence: update the committed markdown after inspecting these results.
from datetime import datetime, timezone

run_finished_at = datetime.now(timezone.utc).isoformat()
summary = spark.sql(f"""
SELECT COUNT(*) AS catalog_rows,
       COUNT(DISTINCT doc_id) AS distinct_doc_ids,
       COUNT_IF(local_path <> '') AS local_rows,
       COUNT_IF(local_path = '') AS reference_only_rows,
       COUNT_IF(status = 'cancelled') AS cancelled_rows,
       COUNT_IF(status IN ('not_found', 'no_pdf', 'no_text', 'failed')) AS attention_rows
FROM {CATALOG}.{SCHEMA}.reference_doc_catalog
""").first()
attention = spark.sql(f"""
SELECT doc_type, doc_id, title, status, note
FROM {CATALOG}.{SCHEMA}.reference_doc_catalog
WHERE status IN ('not_found', 'no_pdf', 'no_text', 'failed')
ORDER BY doc_type, doc_id
""").collect()

print(f"Run finished: {run_finished_at}")
print(f"Catalog rows: {summary['catalog_rows']}; distinct doc IDs: {summary['distinct_doc_ids']}")
print(f"Local: {summary['local_rows']}; reference-only: {summary['reference_only_rows']}; cancelled: {summary['cancelled_rows']}; attention: {summary['attention_rows']}")
if attention:
    print('Rows requiring manual follow-up:')
    for row in attention:
        print(' | '.join(str(row[c]) for c in ('doc_type', 'doc_id', 'title', 'status', 'note')))
else:
    print('No rows require manual follow-up.')
print('Commit these values and any manual download URLs in 06_reference_results.md.')

# COMMAND ----------

# DBTITLE 1,Retire the 2024 CFR PDF (replaced by current eCFR XML)
# Retire the 2024 CFR PDF (replaced by current eCFR XML per part; not indexed)
# Re-applied after every catalog rebuild so the retirement survives re-runs of this notebook.
spark.sql(f"""
UPDATE {CATALOG}.{SCHEMA}.reference_doc_catalog
SET title  = '14 CFR Vol. 1, Parts 1-59 (2024 annual edition)',
    status = 'superseded',
    note   = 'Replaced by current eCFR XML per part; not indexed'
WHERE doc_id = 'cfr-2024-title14-vol1'
""")

retired = spark.sql(f"""
SELECT doc_id, title, status, note
FROM {CATALOG}.{SCHEMA}.reference_doc_catalog
WHERE doc_id = 'cfr-2024-title14-vol1'
""").first()
print(f"CFR retirement re-applied: {retired['doc_id']} → status={retired['status']}, title={retired['title']}")

