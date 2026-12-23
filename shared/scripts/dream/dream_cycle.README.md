# Dream-cycle cron backstop

ABOUTME: Install + operate the scheduled headless backstop that runs the dream cycle when no sign-off did.
ABOUTME: systemd `--user` timer firing `claude -p` over the unprocessed-transcript horizon. NOT enabled by default.

The dream cycle (sleep-time memory consolidation, design
`documentation/designs/sleep-time-consolidation.md`) has three triggers
(OverSteward #114). This is the **backstop**, not the primary:

1. **Sign-off (primary).** Nathan signals end-of-day; the operator finishes
   assigned work, then runs the `/dream` skill once.
2. **Stop-hook reminder.** `.claude/hooks/dream_stop_reminder.py` enqueues each
   ending session and reminds you to run `/dream`.
3. **Cron backstop (this unit).** A nightly headless `claude -p` run over any
   transcripts no sign-off drained — catches nights Nathan closes the laptop
   without signing off, crashed/killed sessions, and the resident Telegraph
   operator (which rarely ends cleanly).

All three converge on the **same** `/dream` procedure and the same engine in
`src/oversteward/dream/`. The cron is **still in-session / Max** — headless Claude
Code uses the subscription, **not** a metered API daemon.

## Safe no-op

Step 1 of `/dream` enumerates only transcripts whose content hash is absent from
the processed ledger. When a sign-off already drained the queue, the backstop run
finds nothing and exits clean — so a nightly tick on top of an already-consolidated
day costs one short headless session and writes nothing.

It is also safe when another run is **in flight**. The `/dream` skill's Step 0
(`scripts/dream.py cycle begin`) takes one machine-wide run lock,
`~/.claude/dream_run.lock`, and every store writer checks it too (OS#690). A tick
that fires at boot while a session's own `/dream` holds the lock stops at once
and records a `skipped` row, "locked by <pid>", in `~/.claude/dream_runs.jsonl`
— a skip never reads as a run. The unit sets `OVERSTEWARD_DREAM_TRIGGER=timer` so
those rows name it. `cycle begin` exits:

- **0** — the lock is held by this run;
- **3** — another live run holds it: skipped, nothing written;
- **2** — the lock or the holder's liveness could not be read: stop and look.

A lock left by a run that died is reclaimed by the next run, with a `reclaimed`
row naming the dead holder.

## Install (systemd `--user`) — explicit, not automatic

Shipping these units does **not** schedule anything. Enabling is a deliberate
operator step (mirroring the operator-supervisor pattern) so a timer never
surprises Nathan:

```bash
mkdir -p ~/.config/systemd/user

cp ~/OverSteward/shared/scripts/dream/dream-cycle.service \
   ~/OverSteward/shared/scripts/dream/dream-cycle.timer \
   ~/.config/systemd/user/

systemctl --user daemon-reload
systemctl --user enable --now dream-cycle.timer   # <- the explicit enable step
loginctl enable-linger "$USER"                    # keep the timer alive across logout
```

Check it: `systemctl --user list-timers dream-cycle.timer` and
`journalctl --user -u dream-cycle.service -f`.

**Check the unit resolves its executable, too:**

```bash
systemd-analyze --user verify ~/.config/systemd/user/dream-cycle.service
```

A systemd `--user` manager's PATH is the system default
(`systemctl --user show-environment` prints it) and does **not** carry
`~/.local/bin`, where the Claude Code CLI installs — so the unit names `claude`
by absolute path (`%h/.local/bin/claude`). If `command -v claude` prints
somewhere else on your machine, edit the `ExecStart` line to match. A bare
`claude` verifies as `Command claude is not executable` and the timer would tick
forever without ever launching anything.

The unit also sets `PATH`, with `~/.local/bin` first, for what the run starts by
bare name (the line replaces the manager's PATH, whose `sbin` and `games`
directories it leaves out): a doc PR's adversarial reviewer is a nested `claude`, and `jq` reads
its verdict. On 2026-12-03 and 2026-12-06 the unit had no such line, neither was
found, and each run left its roadmap PR unopened in a worktree (OS#866). If
`command -v jq` prints a directory not on that line, add it. After an edit, copy
the unit again and run `systemctl --user daemon-reload`.

Disable: `systemctl --user disable --now dream-cycle.timer`.

## crontab alternative

If you prefer cron to systemd. The `PATH` line is needed for the same reason as the
unit's, and cron expands no variable in it, so write your home directory out:

```cron
PATH=/home/<you>/.local/bin:/usr/local/bin:/usr/bin:/bin
30 3 * * *  cd $HOME/OverSteward && PYTHONPATH=$HOME/OverSteward/src OVERSTEWARD_DREAM_TRIGGER=timer claude -p "Run the dream cycle: follow the /dream skill end to end (memory/docs only, never code). If the ledger is current, no-op." >> $HOME/.claude/dream-cron.log 2>&1
```

## Running it by hand

```bash
cd ~/OverSteward
PYTHONPATH=$PWD/src claude -p "Run the dream cycle: follow the /dream skill."
```

Or drive the deterministic steps directly (what the skill calls):

```bash
PYTHONPATH=$PWD/src python scripts/dream.py cycle begin        # take the run lock (exit 3: held)
PYTHONPATH=$PWD/src python scripts/dream.py cycle unprocessed
PYTHONPATH=$PWD/src python scripts/dream.py cycle end --reason "ledger current"
```

`finalize` releases the lock on success; `cycle end --reason` releases it on any
other way out.

## Scope

Backstop trigger only. The consolidation engine, the band/merge logic, the privacy
filter, and the doc-only commit live in `src/oversteward/dream/` and are exercised
identically by all three triggers. **Out of scope** here: the reconciliation passes
(design §13), embeddings/graph (§12), and cross-fleet transcript ingestion.
