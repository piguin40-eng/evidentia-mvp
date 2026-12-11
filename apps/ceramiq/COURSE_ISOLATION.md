# Course isolation — 2026-12-11

Prepared against the exact currently deployed source. Not deployed or activated.

## Required coordination
- Gateway must strip client-provided X-VAI-* headers and inject authenticated X-VAI-User-Id (stable unique ID, letters/digits/_/-, max 64).
- A dedicated random secret (32+ characters) must match gateway X-VAI-Origin-Secret and Render VAI_ORIGIN_SECRET. Do not reuse or rotate a global secret.
- Preserve the existing Basic Auth credentials; proxy supplies them server-side.
- Set CERAMIQ_COURSE_ISOLATION=1 only in coordination with gateway readiness.
- CERAMIQ_COURSE_DATA_DIR is the private storage root. Default /var/tmp/ceramiq-course is ephemeral: current Render service has NO persistent disk. Do not promise retention across restart/deploy. No extra storage has been purchased.
- Do not migrate old shared cases without explicit ownership mapping.
- WordPress must enforce edition expiry on every request, not just entry.

## Verification
python test_course_isolation.py (requires Pillow): real local HTTP, 2 students / 4 concurrent writes, unique IDs, separate manifests/indexes, direct access rejected, private/static traversal blocked. No paid APIs invoked.
Pending: live gateway test with two real test accounts, UI end-to-end, agreed retention and capacity. These tests are not clinical validation.

Rollback: preserve prior deployed commit and gateway configuration; never silently disable isolation while students are active.
