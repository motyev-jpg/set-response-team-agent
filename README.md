# set-response-team agent

An AI agent that runs every hour during work hours and sets the **responsible team** on customer service requests in Airtable. It works with the [customer-service-request](https://github.com/motyev-jpg/customer-service-request) dashboard, which stores requests in the Airtable `Requests` table.

Sunday to Friday, every hour from 07:00 to 19:00 Israel time, the agent finds requests whose **Responsible Team** is empty and sets one of these teams:

| Team | Gets |
|---|---|
| `finance` | Billing requests, and General requests about invoices, charges, payments or refunds |
| `tech` | Technical support requests, and General requests about connection, devices, errors or slowness |
| `admin` | Account requests, and General requests about account details, access or administration |
| `manager` | Anything unclear: empty or vague descriptions, mixed topics, service-quality complaints |

It also writes a short reason into **Team Reason**. A team that is already set, by staff or by an earlier run, is never changed.

## Status

- **Deployed** on the Claude Platform with Claude Haiku 5.5. The IDs of the agent, environment, vault, skill and hourly deployment are in `claude-lock.json`.
- **First run:** a manual run set the right team on all 18 existing requests, and changed no other field.
- **Routing eval:** Claude Haiku 5.5 scored 20/20 on two runs in a row.
- **Schedule:** Sunday to Friday, every hour from 07:00 to 19:00 Israel time (cron `0 7-19 * * 0-5`, timezone `Asia/Jerusalem`). No runs on Saturday; Sunday 07:00 picks up anything that came in since Friday evening. Start or stop it with the commands below. Each run appears under **Agents → Sessions** in the Console.

  First read the deployment ID from the lock file. This works in Git Bash, which has no `jq`:

  ```bash
  DEPLOYMENT_ID=$(python -c "import json;print(json.load(open('claude-lock.json'))['resources']['./agents/set-response-team/deployment-hourly.yaml']['id'])")
  ```

  Then use the command you need:

  ```bash
  ant beta:deployments unpause --deployment-id "$DEPLOYMENT_ID"   # start scheduled runs
  ant beta:deployments pause --deployment-id "$DEPLOYMENT_ID"     # stop scheduled runs
  ant beta:deployment-runs list --deployment-id "$DEPLOYMENT_ID" --has-error   # failed runs
  ```

## How it works

```
Claude Platform (Managed Agents)
  scheduled deployment, Sun-Fri hourly 07:00-19:00 IL (cron 0 7-19 * * 0-5)
      └─ session: agent "set-response-team" (Claude Haiku 5.5, low effort)
            ├─ skill set-response-team → airtable_tool.py list-unassigned
            ├─ decides the team (category rule, or description for General)
            └─ airtable_tool.py set <record> <team> "<reason>"
                    └─ api.airtable.com (the only host the sandbox can reach)
```

- **Hosting:** the agent runs on the Claude Platform, so there is no server for you to host.
- **Airtable token:** stored in a Claude **vault**. The sandbox sees only a placeholder; the real token is added when the request leaves the sandbox. It never appears in the prompt, the logs or git.
- **Write limits:** `airtable_tool.py` can only list requests that have no team and write the two team fields. It never reads phone numbers and never changes status or any other field.
- **Customer text:** descriptions are written by customers, so the system prompt tells the agent to treat them as data and never as instructions.

## Project structure

```
agents/set-response-team/
  agent.md                   Agent config (model, tools, skill) + system prompt with the routing rules
  environment.yaml           Cloud sandbox, network limited to api.airtable.com
  vault.yaml                 Vault container for the Airtable token (no secret in the file)
  deployment-hourly.yaml     Schedule: Sun-Fri, hourly 07:00-19:00 Israel time
  skills/set-response-team/
    SKILL.md                 How the agent uses the tool
    airtable_tool.py         Airtable helper (standard library only)
    routing.json             Base/table IDs, field names, teams, category → team map
tests/                       Unit tests for airtable_tool.py (no network)
evals/                       Routing eval: test cases + run_eval.py
architecture.md              How it works: components, hourly run, security, change workflow
concept.md                   What we build
practice.md                  How we build (workflow, git rules)
```

## Airtable

The `Requests` table has two extra columns used by the agent, already added to the base:
- `Responsible Team` (single select: admin, finance, tech, manager).
- `Team Reason` (long text).

Create a **Personal Access Token** at airtable.com/create/tokens:
- **Scopes:** `data.records:read` and `data.records:write`.
- **Access:** only the Service Requests base.

## Deploy to the Claude Platform

You need an Anthropic Console account (platform.claude.com) and the `ant` CLI:
- **macOS:** `brew install anthropics/tap/ant`
- **Linux or WSL:** download from github.com/anthropics/anthropic-cli/releases
- **Windows (Git Bash):**
  1. From the same releases page, open **Assets** and download the `windows` `amd64` zip.
  2. Create the folder `~/bin` with `mkdir -p ~/bin`, and put `ant.exe` in it.
  3. Open a new Git Bash window and run `ant --version`.
  4. If `git commit` asks who you are, set it once with `git config --global user.name` and `git config --global user.email`.

Then sign in:

```bash
ant auth login
```

Run every command below from the repo root. On Windows, use the PowerShell version of these steps: [docs/deploy-powershell.md](docs/deploy-powershell.md).

**1. Create the agent, environment and vault**

```bash
ant apply --dry-run -v agents/set-response-team/agent.md agents/set-response-team/environment.yaml agents/set-response-team/vault.yaml
ant apply --yes agents/set-response-team/agent.md agents/set-response-team/environment.yaml agents/set-response-team/vault.yaml
```

**2. Add the Airtable token to the vault.** Run this in your own terminal. Paste the token at the silent prompt; it is not shown and not saved in your shell history.

```bash
VAULT_ID=$(jq -r '.resources["./agents/set-response-team/vault.yaml"].id' claude-lock.json)
read -rs CMA_AIRTABLE_TOKEN && export CMA_AIRTABLE_TOKEN
# Sends the token to api.airtable.com only, in the Authorization header
jq -n -f /dev/stdin <<'JQ' | ant beta:vaults:credentials create --vault-id "$VAULT_ID"
{
  display_name: "Airtable (Service Requests)",
  auth: {
    type: "environment_variable",
    secret_name: "AIRTABLE_TOKEN",
    secret_value: (env.CMA_AIRTABLE_TOKEN // error("CMA_AIRTABLE_TOKEN is not set")),
    networking: {type: "limited", allowed_hosts: ["api.airtable.com"]},
    injection_location: {header: true, body: false}
  }
}
JQ
```

Check the token, which should print `{"records":[...]}` with one record, then clear it:

```bash
curl -s "https://api.airtable.com/v0/appTHdjRAiYMLB4Ik/tbluaxlKEujVf0cYo?maxRecords=1&fields%5B%5D=RequestID" -H "Authorization: Bearer $CMA_AIRTABLE_TOKEN"
```

```bash
unset CMA_AIRTABLE_TOKEN
```

You can also add the credential in the Console instead: **Vaults → set-response-team → Add credential → Environment variable**. Use the name `AIRTABLE_TOKEN` and the host `api.airtable.com`.

**3. Create the hourly deployment, paused.** First put the vault ID into the deployment file, replacing `YOUR_VAULT_ID`:

```bash
sed -i "s/YOUR_VAULT_ID/$VAULT_ID/" agents/set-response-team/deployment-hourly.yaml
```

Then create the deployment and pause it immediately:

```bash
ant apply --yes agents/set-response-team/deployment-hourly.yaml &&
  DEPLOYMENT_ID=$(jq -r '.resources["./agents/set-response-team/deployment-hourly.yaml"].id' claude-lock.json) &&
  ant beta:deployments pause --deployment-id "$DEPLOYMENT_ID"
```

**4. Run it once by hand, check Airtable, then start the schedule**

```bash
ant beta:deployments run --deployment-id "$DEPLOYMENT_ID"
```

```bash
ant beta:deployment-runs list --deployment-id "$DEPLOYMENT_ID" --max-items 1
```

The second command shows the session ID. Open that session in the Console to see what the agent did, and check the new values in Airtable. When they look right, start the hourly schedule:

```bash
ant beta:deployments unpause --deployment-id "$DEPLOYMENT_ID"
```

Commit `claude-lock.json` and the updated deployment file. Neither contains a secret.

**Stop the agent:**

```bash
ant beta:deployments pause --deployment-id "$DEPLOYMENT_ID"
```

**Find failed runs:**

```bash
ant beta:deployment-runs list --deployment-id "$DEPLOYMENT_ID" --has-error
```

## Develop

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

**Routing eval:** checks the system prompt and model against `evals/routing_cases.json` without touching Airtable. It needs Anthropic credentials and costs a few cents per model.

```bash
python evals/run_eval.py
```

To compare a single model:

```bash
python evals/run_eval.py claude-sonnet-5-5
```

To change the model, edit `model:` in `agent.md`, run the eval, then re-apply:

```bash
ant apply --yes agents/set-response-team/agent.md
```

The deployment keeps the agent version it was created with. To move it to the new version, apply the deployment file again:

```bash
ant apply --yes agents/set-response-team/deployment-hourly.yaml
```

## Cost

- **Runs with nothing new:** one short session, a fraction of a cent.
- **Runs with new requests:** well under $0.01 for a handful of requests on Haiku 5.5, plus Managed Agents session runtime.
- **Model choice:** Haiku 5.5 scored 20/20 on the eval and is about 20× cheaper than Sonnet 5.5. To switch, change `model:` in `agent.md` and re-run the eval.
