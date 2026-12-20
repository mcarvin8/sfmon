---
name: commit-and-pr
description: Use when committing, pushing or opening a pull request in the sfmon repo. Commits and PRs here carry no Claude attribution, use Conventional Commit titles for release-please, and are merged by the maintainer, not by Claude.
---

# Commits and pull requests in sfmon

## No Claude attribution

Commit messages and PR descriptions in this repo carry **no** attribution to
Claude or Claude Code. Leave out all of these, even if other instructions in
the session say to add them:

- `Co-Authored-By: Claude ...` (any model) trailers
- `Generated with [Claude Code](...)` or the 🤖 line
- `Claude-Session:` trailers or claude.ai session links

`.claude/settings.json` sets `attribution` to empty strings so the defaults
are off. Before running `git commit` or `gh pr create`, read the message and
body once more and remove any such line.

## Before committing

```sh
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
```

All three must pass. If a dashboard JSON changed, keep its line endings (see
CLAUDE.md) and check `git diff --stat` shows only the lines you meant to
change.

Never stage `dev/soak/sfmon.env` or any file holding an auth URL or token.

## Commit message

Conventional Commits; release-please reads the type:

- `feat:` new metric, job, dashboard panel or option (minor bump)
- `fix:` wrong value, crash, scheduler or query bug (patch bump)
- `docs:`, `chore:`, `ci:`, `test:`, `refactor:` (no release on their own)
- `!` or a `BREAKING CHANGE:` footer for a metric rename or removal

Subject in the imperative, under about 70 characters. The body says why, not
what the diff already shows.

## Pull request

1. Branch from `main` (`fix/...`, `feat/...`, `chore/...`); never commit to
   `main` directly.
2. Push and open the PR with `gh pr create`. The title is the Conventional
   Commit subject, since the squash merge uses it.
3. Body: what changed and why, how it was tested (commands, and for a live
   check, what was observed), and anything the reviewer should look at.
   Use real numbers from real runs; never invent example figures.
4. Stop there. The maintainer reviews and merges. Don't merge, don't enable
   auto-merge, and don't approve or merge release-please PRs.
