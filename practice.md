# Practice: how we build set-response-team-agent

This file defines the working process. `concept.md` defines what we build.

## Workflow

1. **Planning phase:** the user may ask for a plan, design or analysis. Claude answers with a plan only: no files are created or changed, and no commits are made.
2. **Build trigger:** Claude starts building only when the user writes **"start build"**. Any other message, including a request for a plan, is not a trigger.
3. **Merge trigger:** Claude merges `dev` into `main` only when the user writes **"please merge"**.
4. **Unclear requests:** if a request is unclear, Claude asks before building.

## Git and GitHub

- **Remote:** `origin`. Repository name: `set-response-team-agent`.
- **Secrets:** never commit secrets (Anthropic API key, Airtable token, `.env`). Keep them in the Claude vault or a local `.env` listed in `.gitignore`. `.env.example` holds placeholders only.
- **Data:** never commit real customer data. Eval cases use fake demo data only.
- **Branches:** two long-lived branches, `main` (stable) and `dev` (work in progress).
  - All build work is committed to `dev`; Claude never commits directly to `main`.
  - After each "start build", Claude commits to `dev` and pushes `dev`.
- **On "please merge":** update `README.md` to match the current state, commit it to `dev`, merge `dev` into `main`, push `main`, and switch back to `dev`.
- **History:** no force-push, no history rewriting, and no deleting branches without explicit approval.
- **Commit messages:** a short imperative summary line, with details in the body when needed.

## Agent changes

- **Config files:** the agent, environment, vault and deployment are defined only by the files in `agents/set-response-team/` and applied with `ant apply`. Do not edit them in the Console, or the files and the platform drift apart.
- **Checks before applying:** after changing the system prompt or the model, run `python evals/run_eval.py` and `pytest`.
- **Lock file:** commit `claude-lock.json` after each `ant apply`.
