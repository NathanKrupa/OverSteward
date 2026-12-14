---
date: 2026-12-14
repo: oversteward
branch: feat/railway-cron-from-repo
issues: []
session_kind: in-session-pickup
duration: "1 session"
reviewer: PASS-WITH-FINDINGS findings=3 tokens=95897
---

# Trajectory — provision a Railway cron built from its own repo

## Context

`railway_cron.py` builds every cron by cloning a sibling service: same source, build and
variables, with the new command and schedule laid over them. The 3p project's first cron (the
hourly send-cap count) has no sibling of that shape: its other services are the CRM's server and
worker images, and cloning either would copy their database URL and app secret into a job that
needs one read-only key.

## Trajectory

`CronSpec` gained `repo` and `branch` beside `like`, with exactly one origin required. A repo
cron's source is the repo and branch, its build comes from the repo's own config file, and its
variables are only the ones given. The restart policy is still forced to `NEVER`, a configured
service of the same name is still a clash, and a `--branch` given with `--like` is refused rather
than ignored. The preview and the commit message name the origin. Railway's API token cannot ask
whether its GitHub app sees a private repo, so that is learned from the first build. Review found
the read-back checked the deploy keys and variable names but never the source, the one input no
earlier read can confirm; it now refuses a re-read whose repo or branch differs from the commit.

## What worked

- [design] Splitting the patch into an origin (sibling or repo) and the shared overlay: every rule the clone path enforced (restart policy, sealed names, name clash) applies to the repo path without a second copy.

## What didn't  (cost: trivial | minutes | hours | blocked)

- [tooling][trivial] The first full-suite run was killed (exit 137) mid-run → remedy: none; re-run in the background passed.

## What was learned

- [functional] Railway's `githubRepos`, `githubRepoBranches` and `gitHubRepoAccessAvailable` all answer "Not Authorized" to the CLI's token, even for a repo it already deploys → promote: none.
