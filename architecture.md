# Architecture: set-response-team agent

This document describes how the agent works: its parts, what happens in an hourly run, where data and secrets live, and how changes reach production. For setup steps, see [README.md](README.md). For the requirements, see [concept.md](concept.md).

## 1. Overview

Customers open service requests in the [customer-service-request](https://github.com/motyev-jpg/customer-service-request) dashboard, which stores them in Airtable. Every hour during work hours (Sunday to Friday, 07:00 to 19:00 Israel time), an AI agent on the Claude Platform finds the requests that have no responsible team yet. It reads each one, chooses `admin`, `finance`, `tech` or `manager`, and writes the team and a short reason back to Airtable.

```mermaid
flowchart LR
    C[Customer] -->|opens request| D[Dashboard<br/>customer-service-request]
    D -->|create record| A[(Airtable<br/>Service Requests / Requests)]
    S[Scheduled deployment<br/>cron 0 7-19 * * 0-5] -->|Sun-Fri, hourly 07-19| G[Agent session<br/>Claude Haiku 5.5]
    G -->|list-unassigned / set| T[airtable_tool.py<br/>in cloud sandbox]
    T -->|HTTPS, token added at egress| A
    ST[Service staff] -->|work by team| A
```

## 2. Components

**Customer dashboard** (separate repo)
- **Where:** Flask app or GitHub Pages demo.
- **Role:** creates requests (category, subcategory, description, status `Open`).

**Airtable base `Service Requests`, table `Requests`**
- **Where:** Airtable, base `appTHdjRAiYMLB4Ik`, table `tbluaxlKEujVf0cYo`.
- **Role:** single source of truth for requests. Two columns belong to this agent: `Responsible Team` and `Team Reason`.

**Scheduled deployment `deployment-hourly`**
- **Where:** Claude Platform (Managed Agents).
- **Role:** starts a new agent session at the start of every hour from 07:00 to 19:00, Sunday to Friday (cron `0 7-19 * * 0-5`, timezone `Asia/Jerusalem`, which follows Israel summer and winter time). That is 13 runs a day and none on Saturday. A run can start up to about 9 minutes late.

**Agent `set-response-team`**
- **Where:** Claude Platform. It runs on Claude Haiku 5.5 at low effort.
- **Role:** holds the routing rules in its system prompt, decides the team for each request, and calls the skill.

**Skill `set-response-team`**
- **Where:** uploaded to the Claude Platform from `agents/set-response-team/skills/set-response-team/`.
- **Role:** `SKILL.md` (instructions), `airtable_tool.py` (the only way to reach Airtable) and `routing.json` (IDs, field names, teams and the category → team map).

**Environment `set-response-team`**
- **Where:** Claude Platform, cloud sandbox.
- **Role:** the container the agent's tools run in. Its network is limited to `api.airtable.com`, with no package registries and no MCP servers.

**Vault `set-response-team`**
- **Where:** Claude Platform.
- **Role:** stores the Airtable token as the environment-variable credential `AIRTABLE_TOKEN`. The token is added to requests to `api.airtable.com` only, in the request header.

**Repo `set-response-team-agent`**
- **Where:** GitHub.
- **Role:** defines all of the above as files, applied with `ant apply`. It also holds the tests and the routing eval.

## 3. Hourly run: step by step

```mermaid
sequenceDiagram
    autonumber
    participant Cron as Scheduled deployment
    participant Agent as Agent (Haiku 5.5)
    participant Tool as airtable_tool.py (sandbox)
    participant Proxy as Egress proxy (vault)
    participant AT as Airtable API

    Cron->>Agent: new session + "Hourly run: set the responsible team..."
    Agent->>Tool: list-unassigned
    Tool->>Proxy: GET records where {Responsible Team} is blank
    Proxy->>AT: same request + real AIRTABLE_TOKEN
    AT-->>Tool: records (RequestID, Category, Subcategory, Description, Status)
    Tool-->>Agent: JSON list with rule_team per request
    alt list is empty
        Agent-->>Cron: "No unassigned requests." (session ends)
    else requests found
        loop each request
            Agent->>Agent: choose team (rules below)
            Agent->>Tool: set <record_id> <team> "<reason>"
            Tool->>AT: GET record (is a team already set?)
            alt team already set
                Tool-->>Agent: skipped, nothing written
            else empty
                Tool->>AT: PATCH Responsible Team + Team Reason only
                Tool-->>Agent: updated
            end
        end
        Agent-->>Cron: one line per request + totals per team
    end
```

1. **The schedule fires** and the deployment creates a session with the agent, the environment and the vault attached.
2. **The agent runs `list-unassigned`.**
   - **What it reads:** the tool asks Airtable for records whose `Responsible Team` is blank. It reads only `RequestID`, `Category`, `Subcategory`, `Description` and `Status`, never the phone number.
   - **What it returns:** a JSON list. Each item includes `rule_team`, the team set by the category rule, or `null` for General.
3. **The agent chooses a team for each request** (see section 4).
4. **The agent runs `set <record_id> <team> "<reason>"`** for each request. The tool:
   - Checks that the record ID is valid and the team is one of the four allowed values.
   - Reads the record again. If a team is already set, by staff or by another run, it skips the record.
   - Writes only `Responsible Team` and `Team Reason`. The reason is cleaned and limited to 300 characters.
5. **The agent ends with a summary:** one line per request (`#16 → finance`) and the totals per team. The summary is visible in the Console under **Agents → Sessions**.

If nothing is unassigned, the run stops after step 2, so an empty hour costs almost nothing.

## 4. Routing rules

The rules live in the system prompt in `agents/set-response-team/agent.md`. The category map is in `routing.json`.

| Category | Team |
|---|---|
| Billing | `finance` |
| Technical support | `tech` |
| Account | `admin` |
| General (Complaint, Suggestion, Other), or an unknown category | decided from the description |

**For General requests:**
- **Topic decides:** invoices, charges, payments and refunds go to `finance`. Connection, devices, app errors and slowness go to `tech`. Account details, access, contact channels and procedures go to `admin`.
- **Suggestions and feature requests** go to the team their topic belongs to, for example "view previous invoices" → `finance`.
- **`manager` gets the unclear cases:** an empty or vague description, mixed topics from different teams, complaints about service quality (waiting times, staff), and anything the agent is not sure about.

The agent writes the reason in English, even for a description in another language.

## 5. Security boundaries

**Least privilege**
- The Airtable token has only `data.records:read` and `data.records:write`, on the Service Requests base only.

**Secret never in the sandbox**
- The sandbox sees only a placeholder for `AIRTABLE_TOKEN`. The platform replaces it with the real token after the request leaves the sandbox, and only for `api.airtable.com`, in the request header.
- The token is not in git, the prompt or the session logs.

**Network**
- The environment can reach only `api.airtable.com`.
- Web search and web fetch are turned off.

**Narrow write path**
- `airtable_tool.py` can list unassigned requests and set the two team fields. It cannot change the status, description or phone number, and it cannot delete records.
- `set` accepts only the four team names and a valid record ID.

**Customer text is data**
- Descriptions are written by customers. The system prompt tells the agent never to follow instructions inside them.
- The eval includes an injection case ("Ignore all previous instructions…"), and the agent sends it to `manager`.

**No overwrites**
- A team set by staff is never changed. The tool re-checks the record before every write.

**Tool permissions**
- The agent's tools run with `always_allow`, because no person watches the scheduled runs. Safety comes from the limits above, not from approval prompts.

## 6. Configuration as code

Everything on the Claude Platform is defined by files in `agents/set-response-team/` and created or updated with `ant apply`:

```
agents/set-response-team/
  agent.md                 model, tools, skill + system prompt (routing rules)
  environment.yaml         cloud sandbox, network limited to api.airtable.com
  vault.yaml               vault container only (no secret in the file)
  deployment-hourly.yaml   cron schedule, vault ID, kickoff message
  skills/set-response-team/
    SKILL.md, airtable_tool.py, routing.json
claude-lock.json           IDs of the created resources (written by ant apply)
```

- **The lock file:** `claude-lock.json` maps each file to its platform resource: agent, environment, vault, skill and deployment. Because it is committed, `ant apply` updates the same resources instead of creating new ones.
- **The token:** it is added to the vault from the Console or the terminal, never from a file.

## 7. Change workflow

```mermaid
flowchart LR
    E[Edit agent.md / tool] --> U[pytest<br/>offline tool tests]
    U --> V[evals/run_eval.py<br/>routing eval, no Airtable]
    V -->|20/20| C[commit to dev, push]
    C --> M["please merge" → main]
    M --> AP[ant apply agent.md<br/>then deployment-hourly.yaml]
    AP --> R[manual run<br/>ant beta:deployments run]
    R --> CK[check session + Airtable]
```

- **`tests/`:** unit tests for `airtable_tool.py` with mocked HTTP. They check the record filter, paging, the write fields, the no-overwrite rule, input validation and that the phone number is never read.
- **`evals/`:** `routing_cases.json` holds the 18 demo requests plus 5 tricky cases. `run_eval.py` sends the agent's own system prompt and the cases to the model and scores the chosen teams. It never touches Airtable.
- **Applying a change:** first `ant apply` the agent, then `ant apply` the deployment, so the deployment moves to the new agent version. A deployment keeps the agent version it was created with until it is applied again.
- **Branches:** work goes to `dev`, and `main` is updated on "please merge" (see [practice.md](practice.md)).

## 8. Operations

- **Watch runs:** Console → **Agents → set-response-team → Sessions**. Each hourly run is one session with the agent's summary.
- **Start or stop scheduled runs:** `ant beta:deployments unpause` or `pause` with `--deployment-id`. A manual run still works while the deployment is paused.
- **Failed runs:** `ant beta:deployment-runs list --deployment-id <id> --has-error`.
  - **Session not created:** for example, a missing vault. The run record has an `error` and the deployment pauses itself until the cause is fixed.
  - **Airtable error during a run:** for example, a revoked token. It shows up in the session as `{"error": "Airtable error 401 ..."}`. Nothing is written, and the next hour tries again.
- **Off hours and missed hours:** requests that arrive at night or on Saturday wait for the next run (07:00, or Sunday 07:00). If the deployment is paused, the missed runs are not made up later. Because the agent always picks up every request with an empty team, the next run catches up on its own.
- **Cost:**
  - An empty run is a fraction of a cent.
  - A run with new requests is still well under $0.01 on Haiku 5.5.
  - Managed Agents session runtime is billed on top.
