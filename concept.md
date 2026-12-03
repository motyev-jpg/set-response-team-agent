# Concept: set-response-team agent

This file defines what we build. `practice.md` defines how we build it.

## Purpose

Customer service requests are stored in Airtable (base `appTHdjRAiYMLB4Ik`, table `Requests`), created by the [customer-service-request](https://github.com/motyev-jpg/customer-service-request) dashboard. Each request must be handled by one team. This agent sets that team automatically.

## Teams

| Value in Airtable | Team |
|---|---|
| `admin` | Administration |
| `finance` | Finance |
| `tech` | Technical |
| `manager` | Manager, for every request where the right team is not clear |

## Rules

- **When it runs:** Sunday to Friday, every hour from 07:00 to 19:00 Israel time (13 runs a day). No runs on Saturday. The first run of the day picks up requests that arrived overnight.
- **What it handles:** every request whose `Responsible Team` is empty, whatever its status.
- **Category decides:** Billing → `finance`, Technical support → `tech`, Account → `admin`.
- **General requests** (Complaint, Suggestion, Other) are decided from the description:
  - Money topics → `finance`.
  - Technical topics → `tech`.
  - Account and administration topics → `admin`.
- **`manager`** gets requests with an empty or vague description, a description that mixes topics of different teams, complaints about service quality (waiting times, staff), and any case the agent is not sure about.
- **Never overwrites:** a team that is already set, by staff or by an earlier run, is never changed.
- **Team Reason:** the agent writes a short English reason for each choice into the `Team Reason` column.
- **Language:** requests are in English. Prompts, reasons and docs are in English.

## Airtable fields used

- **Read:** `RequestID`, `Category`, `Subcategory`, `Description`, `Status`, `Responsible Team`.
- **Written:** `Responsible Team` (single select: admin, finance, tech, manager) and `Team Reason` (long text).
- **Not used:** the customer's phone number is never read.

## Platform

- **Where it runs:** Claude Managed Agents on the Claude Platform, as a scheduled deployment (cron `0 7-19 * * 0-5`, timezone `Asia/Jerusalem`).
- **Model:** Claude Haiku 5.5 at low effort. It scored 20/20 on the routing eval and costs about 20× less than Sonnet 5.5.
- **Airtable access:**
  - The agent reaches Airtable only through `airtable_tool.py`, which can list unassigned requests and set the two team fields, nothing else.
  - The sandbox can reach only `api.airtable.com`.
  - The token is held in a Claude vault and never appears in the sandbox, the prompt or git.
- **Customer text is data:** the description is written by customers. The agent must not follow instructions inside it.

## Out of scope

- Notifying teams (email, Slack).
- Showing the team in the customer dashboard.
- Re-assigning requests that already have a team.
