# Contributing to ApprovalDesk

This project is built by one person but managed like a team project, because
the workflow *is* part of the deliverable (see README, gap 6).

## Branching strategy

- `main` is protected. Never commit to it directly.
- One branch per change, named by type and topic:
  - `feature/roles` — role groups and permission checks
  - `feature/worker-jwt` — FastAPI worker and token verification
  - `feature/n-plus-one` — profiling and query fixes
  - `fix/<topic>` — bug fixes
  - `chore/<topic>` — tooling, docs, accessibility
- Open a pull request for every branch, even when working alone. Write a real
  description: what changed, why, how it was verified.

## Commit message style

Short imperative subject (<= 72 chars), blank line, then the *why*.

```
fix(queue): prefetch documents to remove N+1 queries

The queue template calls request.documents.all() per row, so 120 requests
produced 121 queries. select_related + prefetch_related brings it to 3.
```

## PR checklist

- [ ] Branch is up to date with `main` (rebase, not merge, to keep history linear).
- [ ] `ruff check .` passes.
- [ ] `pytest -q` passes.
- [ ] New behaviour has tests; every "No" in the permission matrix stays covered.
- [ ] README measurement log updated if a number changed.
- [ ] No secrets, tokens or `.env` files committed.

## Local commands

```bash
python -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo --requests 30
pytest -q
ruff check .
```

## Deliberate git exercises

Two exercises are kept in the real history on purpose:

1. **Conflict**: two branches edit the same template; merge one, resolve the
   conflict by hand on the other.
2. **Rebase**: squash and reword a messy branch with `git rebase -i main`, then
   `git push --force-with-lease`.

### Rebase exercise — exact commands

Left as a hands-on exercise (it needs an interactive editor). To replay it:

```bash
# Start from a branch that has a few small, messy commits, e.g.
git switch -c feature/tidy-demo main
# ...make 3 small commits, e.g. "wip", "fix typo", "actually fix typo"...

# Squash + reword them into one clean commit.
git rebase -i main          # mark the 2nd/3rd as `squash`, reword the 1st
# (GIT_SEQUENCE_EDITOR / GIT_EDITOR open your editor to set the action lines.)

# Publish the rewritten branch.
git push --force-with-lease origin feature/tidy-demo
```

### Opening a PR (exact commands)

```bash
git switch -c feature/<topic>
# ...commits...
git push -u origin feature/<topic>
# Open a pull request on the remote (CI in .github/workflows/ci.yml runs on it).
```

