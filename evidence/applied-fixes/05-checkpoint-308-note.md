# Fix 05: checkpoint 308 log note (finding V6)

Status: no public fix. Optional internal erratum only.

## Evidence

- `~/workspace/goals/project-vultur-exoplanet-hunt/hidden_files/checkpoint-309-2026-12-07.md:8`: "No checkpoint-308 .md log file exists (ckpt-308 ran and produced snap/err/mem/outage/totals raw files plus the ckpt-309 bodies, but no checkpoint-308-2026-12-07.md was written)."
- `~/workspace/goals/project-vultur-exoplanet-hunt/hidden_files/checkpoint-308-2026-12-07.md:1`: "# VULTUR rotation checkpoint 308 — 2026-12-07 ~02:45–03:47 WIB"

Both files sit in `hidden_files/`. No public claim, README, or Skydex line depends on whether the checkpoint-308 log exists. A reader outside the project never sees either file.

## Optional internal erratum

If Gilang wants the log trail clean, append one line to checkpoint-309 under its Note section. Do not rewrite the original note; it records what that run believed at the time.

```markdown
Erratum: checkpoint-308-2026-12-07.md does exist in this directory (written by the ckpt-308 run, ~02:45-03:47 WIB). The note above was wrong.
```

## Impact

Before and after, every public number stays the same. The erratum only saves a future session from hunting for a file that is already there.
