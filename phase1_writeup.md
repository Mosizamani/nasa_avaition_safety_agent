# 06 reference-document download evidence

## Verified baseline — 2026-12-15

The Phase 1 legacy catalog was aligned to 06's canonical schema without a download run:

- `main.asrs.reference_doc_catalog`: **14 rows**, 14 distinct `doc_id` values.
- Seven `exists` rows retain local files; seven `reference-only` rows remain web sources.
- One expected `cancelled` row: AC 43-204. Six `reference-only` eCFR rows and the AD database have no `downloaded_at`; this is not a failure.
- All 14 source URLs are populated; no download has been performed by 06.

Canonical columns: `doc_type`, `doc_id`, `title`, `version_or_date`, `source_url`, `local_path`, `status`, `note`, `downloaded_at`.

## Final run — pending

Run 06 on a classic cluster with outbound internet access. Record the evidence below from the final cell's output.

| Evidence | Result |
|---|---|
| Run finished at (UTC) | _pending_ |
| Catalog rows / distinct doc IDs | _pending_ |
| Local / reference-only / cancelled rows | _pending_ |
| Rows requiring manual follow-up | _pending_ |
| Manual downloads | _none recorded yet_ |

Reference-only, `exists`, and `downloaded` statuses do not require manual follow-up. Record only `failed`, `not_found`, `no_pdf`, `no_text`, or similar attention statuses in the follow-up table.
