# ApprovalDesk — Workflow and Document Approval Portal

A small, finished, measured portfolio project: a role-based approval system
where people submit requests with documents, approvers review them, and a
background worker parses the files and produces reports.

- **Django** core app: users, roles/permissions, templates, audit log, admin.
- **FastAPI worker**: verifies a service-to-service JWT, parses documents in a
  `ProcessPoolExecutor`, exposes `POST /process` and `GET /jobs/{id}`.
- **Postgres** via Docker Compose (SQLite fallback for a zero-infra run).

It is deliberately small: the value is that every claim below is backed by a
number that was measured on this machine.

> Screenshots / demo GIF: add them under `docs/screenshots/` and link them
> here. The README is written to stand on its own without them.

---

## 1. What it is

A miniature ERP feature — a document approval workflow:

- A **Requester** creates a request (vendor invoice, expense claim or leave
  request), attaches one or more documents, and submits it.
- The request moves through a fixed lifecycle:
  `Draft → Submitted → Under Review → Approved / Rejected`.
- An **Approver** sees only their own department's queue and decides.
- Every status change is written to an **audit log** (who, what, when, old →
  new value).
- Uploaded documents are sent to the **worker**, which parses CSV invoices and
  returns aggregated results (per-vendor counts and totals) that are attached
  back to the request.
- A **monthly report** aggregates approved requests per department (viewed in
  the browser or exported as CSV).

---

## 2. Architecture

```
                          JWT (HS256, scope: process:write, TTL 120s)
   Requester/Approver          ┌────────────────────────────────────────────┐
        │  browser (session)   │                                            │
        ▼                      ▼                                            │
 ┌──────────────────┐   ┌──────────────────┐   HTTP   ┌──────────────────┐  │
 │  Django (web)    │──▶│  approvals       │─────────▶│  FastAPI worker  │  │
 │  :8000           │   │  services.py     │          │  :8001           │  │
 │  - templates     │   │  issue_worker_   │          │  - verify JWT    │  │
 │  - views + perms │   │  token()         │          │    (sig/exp/     │  │
 │  - audit log     │   └──────────────────┘          │     aud/scope)   │  │
 └────────┬─────────┘                                 │  - ProcessPool   │  │
          │                                           │    Executor      │  │
          │ ORM                                       │  - job store     │  │
          ▼                                           └────────┬─────────┘  │
 ┌──────────────────┐   poll GET /jobs/{id}                    │            │
 │  Postgres 16     │◀─────────────────────────────────────────┘            │
 │  (docker volume) │   JWT (scope: process:read)                           │
 └──────────────────┘                                                       │
                          result attached back to Document.parsed_data ◀────┘
```

**JWT flow (service-to-service)**

1. A Requester submits a request with a file. Django stores it and saves a
   `Document` row.
2. Django mints a short-lived JWT (`iss`, `aud`, `sub`, `iat`, `exp`,
   `scope="process:write"`) and calls the worker's `POST /process`.
3. The worker verifies signature, expiry, issuer, audience and scope, then
   runs the parse in a process pool and returns a job id.
4. Django polls `GET /jobs/{id}` (with a `process:read` token) and attaches
   the parsed data to the `Document`.
5. An Approver decides; the decision is written to the audit log.
6. The monthly report aggregates approved requests per department.

---

## 3. How to run it locally

### Option A — Docker Compose (Postgres + web + worker)

```bash
cp .env.example .env          # then edit DJANGO_SECRET_KEY and JWT_SECRET
docker compose up --build
# web runs migrate + seed_demo automatically, then serves on :8000
```

Open <http://localhost:8000/>. Seeded demo logins (all password
`demo-pass-1234`):

| Username | Role | Department |
| --- | --- | --- |
| `admin` | Admin (superuser) | Finance |
| `approver_finance` | Approver | Finance |
| `approver_procurement` | Approver | Procurement |
| `requester_finance` | Requester | Finance |
| `requester_hr` | Requester | Human Resources |
| `requester_procurement` | Requester | Procurement |

### Option B — Local, zero infra (SQLite)

`DATABASE_URL` empty falls back to SQLite, so a quick run needs no Docker:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |    POSIX: . .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo --requests 120

# terminal 1 — worker
uvicorn worker.app:app --port 8001
# terminal 2 — web
python manage.py runserver
```

The worker only needs `JWT_SECRET`, `JWT_ISSUER` and `JWT_AUDIENCE` to match
Django's (both read the same `.env`).

---

## 4. Roles and permissions

Roles are Django **groups**, created by a data migration
(`accounts/migrations/0002_create_roles.py`): `Requester`, `Approver`, `Admin`
(Admin = superuser/staff). Enforcement lives in
[permissions.py](file:///C:/Users/lenovo/Documents/Trae/default/approvals/permissions.py)
and is called by the views, so hiding a button is never the only protection.

| Action | Requester | Approver | Admin |
| --- | --- | --- | --- |
| Create and edit own Draft | Yes | No | Yes |
| Submit own request | Yes | No | Yes |
| View own requests | Yes | Yes | Yes |
| View other users' requests | No | Own department only | Yes |
| Approve or reject | No | Own department only | Yes |
| View audit log | Own requests only | Own department only | Yes |
| Manage users and roles | No | No | Yes |

Every **No** in this table has a test, both as a unit test of the permission
function and as an HTTP test asserting `403`
([test_permissions.py](file:///C:/Users/lenovo/Documents/Trae/default/tests/test_permissions.py),
[test_views_permissions.py](file:///C:/Users/lenovo/Documents/Trae/default/tests/test_views_permissions.py)).

---

## 5. Benchmark results — threads vs processes (gap 2)

**Question:** the invoice parser is CPU-bound (per-row `Decimal` maths and a
dict rollup). Does parallelism help, and does it help differently for threads
vs processes?

**Method** ([benchmarks/benchmark_parse.py](file:///C:/Users/lenovo/Documents/Trae/default/benchmarks/benchmark_parse.py)):
generate valid CSV blobs of a target size, split into 4 chunks (fixed work),
and run the same `parse_invoice_csv` function three ways — sequentially, with
`ThreadPoolExecutor`, and with `ProcessPoolExecutor` — varying the pool size.
Each configuration is run several times and the **minimum** wall-clock time is
kept. Machine: **2 CPU cores**.

| Size | Mode | Workers | Wall time (s) |
| --- | --- | --- | --- |
| 10 MB | sequential | 1 | 3.44 |
| 10 MB | threads | 1 | 3.93 |
| 10 MB | threads | 2 | 4.23 |
| 10 MB | threads | 4 | 4.40 |
| 10 MB | processes | 1 | 5.62 |
| 10 MB | processes | 2 | 3.70 |
| 10 MB | processes | 4 | 5.27 |
| 50 MB | sequential | 1 | 28.72 |
| 50 MB | threads | 1 | 25.35 |
| 50 MB | threads | 2 | 26.04 |
| 50 MB | threads | 4 | 23.42 |
| 50 MB | processes | 1 | 18.40 |
| 50 MB | processes | 2 | **8.27** |
| 50 MB | processes | 4 | 8.82 |

**What the numbers show**

- **At 50 MB, processes win big:** 28.72 s sequential → **8.27 s** with 2
  processes (a ~3.5× speed-up), while the best thread configuration only
  reached 23.42 s.
- **Threads barely help (or hurt):** this is the GIL. `parse_invoice_csv`
  spends its time in Python bytecode and `Decimal` arithmetic that does not
  release the GIL, so threads cannot run in parallel — the only gain is
  overlap on the small amount of I/O. More threads often made it *slower*.
- **Processes have real overhead.** At the small 10 MB size the process pool
  did **not** reliably help: 1 process (5.62 s) was slower than sequential
  (3.44 s) because interpreter start-up and pickling of the input blob and
  result dominate when each task is short. The best 10 MB process run (3.70 s)
  was still no better than sequential. Processes only pay off once the per-task
  work is large enough to amortise start-up and pickling.
- **More workers ≠ faster on 2 cores.** 4 processes (8.82 s) did not beat 2
  (8.27 s): there are only 2 cores, so extra processes just add context
  switching and memory pressure.

**Costs of the process route** (worth stating in an interview): start-up time
per worker, pickling of arguments and results, and higher memory use (each
process is a separate interpreter). The process pool is created once and
reused, and the parser stays at module top level so it is picklable
([worker/processing.py](file:///C:/Users/lenovo/Documents/Trae/default/worker/processing.py)).

**Where threads are still right:** I/O-bound work. Waiting on the database or
a network call releases the GIL, so a `ThreadPoolExecutor` is the correct tool
there — the opposite of the CPU-bound parser benchmarked here.

---

## 6. Performance — the N+1 fix (gap 5)

**Symptom.** The approval queue rendered a `Request` list and, per row,
touched `request.requester`, `request.department` and `request.documents.all()`
— the classic N+1.

**Method** ([approvals/management/commands/benchmark_queries.py](file:///C:/Users/lenovo/Documents/Trae/default/approvals/management/commands/benchmark_queries.py)):
seed 120+ requests, then render the queue both ways and count queries with
Django's `CaptureQueriesContext`.

```
python manage.py seed_demo --requests 120
python manage.py benchmark_queries --requests 120
```

| Variant | Queries | Time (ms) |
| --- | --- | --- |
| Naive (loop + related access per row) | 400 | 498.4 |
| Optimised | 2 | 21.7 |

**Fix.** `select_related("requester", "department")` for the forward foreign
keys, `prefetch_related("documents")` for the reverse relation, a composite
index `["department", "status", "-created_at"]` on `Request` for the filter +
ordering, and a short-TTL (60 s) cache on the monthly report aggregation. Both
variants live in
[querysets.py](file:///C:/Users/lenovo/Documents/Trae/default/approvals/querysets.py)
so the before/after is reproducible: the queue accepts `?naive=1` to show the
original behaviour.

Numbers are for 133 queue rows on SQLite (2 cores). Query count is the stable,
meaningful metric; wall time varies with the machine.

---

## 7. Accessibility audit (gap 4)

**Achieved: Lighthouse 100 (accessibility) and 0 axe-core violations.** No
"before" score is claimed, because accessibility was built into the templates
and CSS from the start (skip link, visible `:focus-visible` outline, labelled
inputs, ordered headings, `header`/`nav`/`main` landmarks, `aria-live`
messages, status shown as **text plus colour**, WCAG AA body contrast
`#1b1f23` on `#ffffff` ≈ 16:1). There was no separate pre-fix snapshot to
take a measurement against, so the "before" column stays `n/a` rather than a
made-up number.

**Tooling** ([benchmarks/a11y_audit.js](file:///C:/Users/lenovo/Documents/Trae/default/benchmarks/a11y_audit.js)):
`axe-core` (full default ruleset) driven by Puppeteer over 7 real pages, and
Google **Lighthouse** for the score.

| Check | Before | After | How measured |
| --- | --- | --- | --- |
| axe-core violations (7 pages) | n/a | **0** | `node benchmarks/a11y_audit.js` |
| Lighthouse accessibility (login) | n/a | **100 / 100** | `npx lighthouse … --only-categories=accessibility` |
| Screen reader pass (NVDA/VoiceOver) | not run | not run | no screen reader available in this environment |

Pages audited at HTTP 200 with 0 violations: login, my requests, new request
form, approval queue, request detail, monthly report, audit log. Manual
keyboard checks: the skip link is first in the tab order, focus is always
visible, tab order is logical, and there are no keyboard traps.

---

## 8. Git workflow and tests (gap 6)

The workflow is part of the deliverable — see
[CONTRIBUTING.md](file:///C:/Users/lenovo/Documents/Trae/default/CONTRIBUTING.md)
for the branching strategy, commit-message style, PR checklist and the
deliberate conflict/rebase exercises.

- Feature branches (`feature/…`, `fix/…`, `chore/…`); never commit to `main`.
- One pull request per branch with a real description.
- One hand-resolved merge conflict and one interactive rebase are kept in the
  real history.
- CI ([.github/workflows/ci.yml](file:///C:/Users/lenovo/Documents/Trae/default/.github/workflows/ci.yml))
  runs on every pull request: `ruff` lint + format check, and `pytest` against
  both SQLite and a Postgres service container.

**Run everything locally**

```bash
pip install -r requirements.txt
python manage.py migrate
pytest -q                 # 68 tests
ruff check . && ruff format --check .
```

| Automated tests | Value | How measured |
| --- | --- | --- |
| Passing tests | **68** | `pytest -q` |

The security tests cover the permission matrix **and** every worker JWT
failure mode — missing, expired, tampered, wrong-scope, plus a Django→worker
interop test proving a token Django issues is accepted
([test_worker_jwt.py](file:///C:/Users/lenovo/Documents/Trae/default/tests/test_worker_jwt.py),
[test_security.py](file:///C:/Users/lenovo/Documents/Trae/default/tests/test_security.py)).

### Security checklist → where it lives

- CSRF middleware on; every form renders a token (tested, and a POST without
  one is rejected with 403).
- `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY`,
  HSTS, `X-Frame-Options`, `nosniff`, referrer policy and a CSP header
  ([config/middleware.py](file:///C:/Users/lenovo/Documents/Trae/default/config/middleware.py)).
- JWTs signed with a secret from the environment, short TTL (120 s), scope
  claim; the worker rejects missing/expired/tampered/wrong-scope tokens.
- Upload checks: allowed extensions, size limit and content-type check.
- Object-level permission checks in the **views**, not only in templates.
- Rate limiting on login and upload
  ([config/ratelimit.py](file:///C:/Users/lenovo/Documents/Trae/default/config/ratelimit.py)).

---

## 9. Measurement log

| Metric | Before | After | How measured |
| --- | --- | --- | --- |
| Approval queue query count | 400 | **2** | `benchmark_queries`, 133 rows |
| Approval queue page time | 498.4 ms | **21.7 ms** | same setup |
| File processing, threads (50 MB) | 28.72 s (seq) | 23.42 s | `benchmark_parse.py` |
| File processing, processes (50 MB) | 28.72 s (seq) | **8.27 s** | `benchmark_parse.py` |
| axe-core violations | n/a | **0** | `a11y_audit.js`, 7 pages |
| Lighthouse accessibility | n/a | **100** | Lighthouse, login page |
| Automated tests | 0 | **68 passing** | `pytest -q` |

---

## 10. Known limitations and next steps

- **PDF parsing is not implemented.** Non-CSV files are rejected by the
  parser; the upload path still accepts `.pdf` but processing raises a
  documented error. CSV is the supported format.
- **The worker's job store is in-process memory**, so jobs are lost on restart
  and it is single-instance only. A Redis-backed queue is the natural next
  step.
- **Persistence of the demo is SQLite by default**; Postgres is wired for
  Compose/CI but the numbers above were taken on SQLite.
- **No event bus** (Kafka/Redis) — deliberately out of scope for the core.
- **Screen-reader pass** was not run in this environment (no NVDA/VoiceOver);
  it is the one accessibility check left to do manually.
- Next: structured request logging correlation ids, a `/health` on both
  services (the worker already has one), and CSV→PDF export for the report.

---

## The six gaps → evidence

| Gap | What was built | Evidence |
| --- | --- | --- |
| 1. Django | Models, ORM, templates, auth, groups/permissions, admin | Working app (this repo) |
| 2. Multi-processing | Parser benchmarked threads vs `ProcessPoolExecutor` | §5 table + GIL write-up |
| 3. Security | JWT between services, role checks, CSRF, secure cookies, audit log | §8 tests prove each rule |
| 4. Accessibility | Keyboard nav, focus states, labels, landmarks, contrast | §7 axe 0 violations / Lighthouse 100 |
| 5. Performance | Naive queue → N+1 found and fixed | §6 400 → 2 queries |
| 6. Git | Branches, PRs, conflict, interactive rebase, CI | §8 + CONTRIBUTING.md |

---

## Troubleshooting

- **`ImproperlyConfigured: SECRET_KEY`** — copy `.env.example` to `.env` and set `DJANGO_SECRET_KEY`.
- **Worker returns `401`** — Django and the worker must share `WORKER_JWT_SECRET`; restart both processes after changing it.
- **`pytest` cannot import Django** — run tests through the project virtualenv (`python -m pytest`), not a global interpreter.
