# CLAUDE.md

**Required first step in every session: read `AGENTS.md` in full.** It holds the permanent rules for this repository. Do not begin work until you have read it, then read `context/14-progress-tracker.md` and `context/13-build-plan.md`.

## Claude-specific notes

- Start each task by stating the **task ID** and a short plan, then implement only that task.
- Reusable commands live in `.claude/commands/`:
  - `/next-task` — find and plan the next unchecked task.
  - `/verify` — run the full check suite and report honestly.
  - `/finish-task` — update the build plan, progress tracker, and ADRs.
- Prefer editing files over rewriting them. Use targeted edits.
- Run commands rather than assuming results. If something cannot run in the current environment (for example Docker), say so explicitly and list what remains unverified.
- Keep final reports short: task ID, changes, commands run and outcomes, known issues, next task ID. Then stop and wait.
- Do not read or modify `.env`. Use `.env.example` for variable names.
