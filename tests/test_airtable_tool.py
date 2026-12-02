import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

sys.dont_write_bytecode = True  # keep __pycache__ out of the skill directory that gets uploaded
SKILL = Path(__file__).resolve().parents[1] / "agents" / "set-response-team" / "skills" / "set-response-team"
sys.path.insert(0, str(SKILL))
import airtable_tool as at  # noqa: E402

REC = "rec4XSbBK5thJykS8"


class FakeAirtable(at.Airtable):
    """Records the HTTP calls instead of sending them."""

    def __init__(self, responses):
        super().__init__("test-token")
        self.responses = list(responses)
        self.calls = []

    def _request(self, method, url, body=None):
        self.calls.append((method, url, body))
        return self.responses.pop(0)


def record(rid, category, description="", team=None, num=1):
    fields = {"RequestID": num, "Category": category, "Subcategory": "Other",
              "Status": "Open", "Description": description}
    if team:
        fields["Responsible Team"] = team
    return {"id": rid, "fields": fields}


def test_list_filters_on_empty_team_and_adds_rule_team():
    client = FakeAirtable([{"records": [
        record("recAAAAAAAAAAAAAA1", "Billing", "charged twice", num=1),
        record("recAAAAAAAAAAAAAA2", "General", "invoice is not clear", num=2),
    ]}])
    items = at.cmd_list(client)
    method, url, _ = client.calls[0]
    query = parse_qs(urlparse(url).query)
    assert method == "GET"
    assert query["filterByFormula"] == ["{Responsible Team}=BLANK()"]
    assert "Phone" not in query["fields[]"]  # no personal data is read
    assert [i["rule_team"] for i in items] == ["finance", None]
    assert items[1]["description"] == "invoice is not clear"


def test_list_follows_pagination():
    client = FakeAirtable([
        {"records": [record("recAAAAAAAAAAAAAA1", "Account")], "offset": "itr1"},
        {"records": [record("recAAAAAAAAAAAAAA2", "Technical support")]},
    ])
    items = at.cmd_list(client)
    assert [i["rule_team"] for i in items] == ["admin", "tech"]
    assert "offset=itr1" in client.calls[1][1]


def test_set_writes_only_team_fields():
    client = FakeAirtable([record(REC, "General"), {}])
    result = at.cmd_set(client, REC, "finance", "Unclear\ninvoice.")
    method, url, body = client.calls[1]
    assert method == "PATCH" and url.endswith(f"/{REC}")
    assert body == {"fields": {"Responsible Team": "finance", "Team Reason": "Unclear invoice."}}
    assert result["status"] == "updated"


def test_set_never_overwrites_existing_team():
    client = FakeAirtable([record(REC, "General", team={"name": "tech"})])
    result = at.cmd_set(client, REC, "finance", "x")
    assert result["status"] == "skipped" and result["team"] == "tech"
    assert len(client.calls) == 1  # no PATCH


@pytest.mark.parametrize("team", ["Finance", "sales", "", "admin; rm -rf /"])
def test_set_rejects_unknown_team(team):
    client = FakeAirtable([])
    with pytest.raises(ValueError):
        at.cmd_set(client, REC, team, "x")
    assert client.calls == []


@pytest.mark.parametrize("rid", ["", "rec123", "tblAAAAAAAAAAAAAA1", "recAAAAAAAAAAAAAA1/../x"])
def test_set_rejects_bad_record_id(rid):
    with pytest.raises(ValueError):
        at.cmd_set(FakeAirtable([]), rid, "admin", "x")


def test_reason_is_trimmed():
    assert len(at.clean_reason("a" * 1000)) == at.MAX_REASON


def test_main_prints_json_error_without_token(monkeypatch, capsys):
    monkeypatch.delenv("AIRTABLE_TOKEN", raising=False)
    assert at.main(["list-unassigned"]) == 1
    assert "AIRTABLE_TOKEN" in json.loads(capsys.readouterr().out)["error"]


def test_main_set_usage(capsys):
    assert at.main(["set", REC, "admin"], client=FakeAirtable([])) == 1
    assert "usage" in json.loads(capsys.readouterr().out)["error"]


def test_routing_teams_are_the_four_allowed():
    assert at.TEAMS == ("admin", "finance", "tech", "manager")
    assert set(at.ROUTING["category_team"].values()) <= set(at.TEAMS)
