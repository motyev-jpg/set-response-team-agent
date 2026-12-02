---
name: set-response-team
description: Read customer service requests from Airtable that have no responsible team, and set the team (admin, finance, tech or manager) on each one. Use for every hourly team-assignment run.
---

# Set response team

`airtable_tool.py` sits in this skill's directory, next to this file. If you don't know the path, find it with a glob for `**/set-response-team/airtable_tool.py`. It needs only `python3` (standard library) and reads the Airtable token from `AIRTABLE_TOKEN`, which is already set.

## Commands

```bash
python3 <skill-dir>/airtable_tool.py list-unassigned
```
Prints a JSON list with one item per request whose `Responsible Team` is empty:
`record_id`, `request_id`, `category`, `subcategory`, `status`, `rule_team`, `description`.
`rule_team` is the team set by the category rule, or `null` when you must decide from the description.

```bash
python3 <skill-dir>/airtable_tool.py set <record_id> <team> "<reason>"
```
- `team` is exactly one of `admin`, `finance`, `tech`, `manager`.
- `reason` is one short English sentence.
- The command never overwrites a team that is already set (it answers `"status": "skipped"`).
- On failure it prints `{"error": ...}` and exits with code 1.

These two commands are the only way to reach Airtable. Do not call the Airtable API any other way.
