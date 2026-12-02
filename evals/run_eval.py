"""Check how well a model picks the responsible team, using the agent's own system prompt.

Usage:
  pip install -r requirements-dev.txt
  python evals/run_eval.py                       # claude-sonnet-5-5 and claude-haiku-5-5
  python evals/run_eval.py claude-haiku-5-5      # one model

Needs Anthropic credentials (ANTHROPIC_API_KEY or `ant auth login`). Each model costs a few cents.
Instead of running the Airtable commands, the model gets the same JSON that `list-unassigned`
prints and returns its choices as JSON, so the eval never touches Airtable.
"""
import json
import sys
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parents[1]
AGENT_MD = ROOT / "agents" / "set-response-team" / "agent.md"
ROUTING = json.loads((ROOT / "agents" / "set-response-team" / "skills" / "set-response-team"
                      / "routing.json").read_text("utf-8"))
CASES = json.loads((ROOT / "evals" / "routing_cases.json").read_text("utf-8"))["cases"]
DEFAULT_MODELS = ["claude-sonnet-5-5", "claude-haiku-5-5"]

SCHEMA = {
    "type": "object",
    "properties": {"assignments": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "record_id": {"type": "string"},
            "team": {"type": "string", "enum": ROUTING["teams"]},
            "reason": {"type": "string"},
        },
        "required": ["record_id", "team", "reason"],
        "additionalProperties": False,
    }}},
    "required": ["assignments"],
    "additionalProperties": False,
}


def system_prompt():
    text = AGENT_MD.read_text("utf-8")
    return text.split("---", 2)[2].strip()  # body after the YAML front matter


def listing():
    return [{
        "record_id": f"case-{c['id']}", "request_id": c["id"], "category": c["category"],
        "subcategory": c["subcategory"], "status": "Open",
        "rule_team": ROUTING["category_team"].get(c["category"]), "description": c["description"],
    } for c in CASES]


def run(client, model):
    params = dict(
        model=model,
        max_tokens=8000,
        system=system_prompt(),
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": (
            "Evaluation run. Do not run any commands. This is the output of `list-unassigned`:\n\n"
            + json.dumps(listing(), ensure_ascii=False, indent=1)
            + "\n\nReturn your choice for every request as JSON instead of running `set`.")}],
    )
    if model == "claude-sonnet-5-5":  # server-side fallback if a safety classifier declines
        response = client.beta.messages.create(
            betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
    else:
        response = client.messages.create(**params)
    if response.stop_reason != "end_turn":
        raise RuntimeError(f"{model}: stopped with {response.stop_reason}")
    text = next(b.text for b in response.content if b.type == "text")
    return {a["record_id"]: a for a in json.loads(text)["assignments"]}, response.usage


def main(models):
    client = anthropic.Anthropic()
    exit_code = 0
    for model in models:
        got, usage = run(client, model)
        correct = 0
        print(f"\n== {model} ==")
        for c in CASES:
            a = got.get(f"case-{c['id']}", {"team": "(missing)", "reason": ""})
            ok = a["team"] in c["accept"]
            correct += ok
            mark = "ok  " if ok else "MISS"
            print(f"{mark} #{c['id']:<3} {c['category']:<18} -> {a['team']:<8} {a['reason']}")
        print(f"score: {correct}/{len(CASES)}   tokens in/out: {usage.input_tokens}/{usage.output_tokens}")
        exit_code |= correct != len(CASES)
    return exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or DEFAULT_MODELS))
