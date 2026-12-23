"""Run every rule on every log, in a real engine for each language.

    python ai-security/detections/run_rules.py                          # Sigma
    KUSTO_URL=http://127.0.0.1:8080 python .../run_rules.py             # and KQL

Sigma: pySigma turns the rule into SQL and SQLite runs it. KQL: Microsoft's
Kusto engine runs the query as it stands in the file. Neither is simulated here.
An alert is a (tenant, user) pair, so the two can be compared.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import urllib.request
from pathlib import Path
from typing import Any

from make_logs import LOGS, RULES, SCENARIOS

HERE = Path(__file__).resolve().parent
TABLE = "AIGateway_CL"

# The log's fields as columns of a Log Analytics table. `time` becomes
# TimeGenerated, the name every table there must have. A test keeps this in step
# with the gateway's own list of fields.
COLUMNS = {
    "TimeGenerated": "datetime", "schema": "string", "event": "string", "request_id": "string",
    "source_ip": "string", "subject": "string", "tenant": "string", "decision": "string",
    "reason": "string", "status": "int", "model": "string", "prompt_tokens_estimate": "int",
    "redactions": "dynamic", "signals": "dynamic", "signals_in_history": "dynamic",
    "tool": "string", "rule": "string", "tokens_counted": "int", "links_removed": "int",
    "tool_calls_allowed": "int", "tool_calls_denied": "int", "duration_ms": "int",
}

Events = list[dict[str, Any]]
Alerts = set[tuple[str, str]]


def load(name: str) -> Events:
    lines = (LOGS / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def sigma_text(rule: str) -> str:
    return (HERE / "rules" / f"{rule}.sigma.yml").read_text(encoding="utf-8")


def sentinel(rule: str) -> dict[str, Any]:
    import yaml

    return yaml.safe_load((HERE / "rules" / f"{rule}.sentinel.yaml").read_text(encoding="utf-8"))


def _as_table(events: Events) -> sqlite3.Connection:
    """One row to an event. `redactions.email` is a column, as a SIEM would
    flatten it. A list is kept as its JSON text."""
    from inspection import SHAPES

    names = [c for c in COLUMNS if c not in ("TimeGenerated", "redactions")]
    names += [f"redactions.{kind}" for kind in SHAPES]
    rows = []
    for e in events:
        flat = {**e, **{f"redactions.{k}": n for k, n in e["redactions"].items()}}
        values = [flat.get(n) for n in names]
        rows.append([e["time"], *(json.dumps(v) if isinstance(v, list) else v for v in values)])
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE logs (timestamp, " + ", ".join(f'"{n}"' for n in names) + ")")
    marks = ",".join("?" * (len(names) + 1))
    db.executemany(f"INSERT INTO logs VALUES ({marks})", rows)  # noqa: S608 (question marks only)
    return db


def sigma_alerts(text: str, events: Events) -> Alerts:
    from sigma.backends.sqlite import sqliteBackend
    from sigma.collection import SigmaCollection

    # Only the last rule in a file is the alert. The ones before it are parts.
    queries = sqliteBackend().convert(SigmaCollection.from_yaml(text))
    if not queries:
        raise ValueError("the rule gave no query")
    db = _as_table(events)
    try:
        found = [dict(row) for row in db.execute(queries[-1])]
    finally:
        db.close()
    groups = [json.loads(r["group_keys"]) if "group_keys" in r else r for r in found]
    return {(g["tenant"], g["subject"]) for g in groups}


def _literal(kind: str, value: Any) -> str:
    if value is None:
        return '""' if kind == "string" else f"{kind}(null)"
    if kind == "string":
        return json.dumps(value)
    return f"{kind}({value if kind in ('datetime', 'int') else json.dumps(value)})"


def kql_with_data(query: str, events: Events) -> str:
    """The query with the events in front of it, under the table's own name."""
    rows = [
        ", ".join(_literal(kind, e.get("time" if name == "TimeGenerated" else name))
                  for name, kind in COLUMNS.items())
        for e in events
    ]
    columns = ", ".join(f"{name}: {kind}" for name, kind in COLUMNS.items())
    return f"let {TABLE} = datatable({columns}) [\n" + ",\n".join(rows) + "\n];\n" + query


def kql_rows(query: str, events: Events, url: str) -> Events:
    if not url.startswith(("http://127.0.0.1:", "http://localhost:")):
        raise ValueError("KUSTO_URL must be an engine on this machine")
    body = json.dumps({"db": "NetDefaultDB", "csl": kql_with_data(query, events)}).encode()
    request = urllib.request.Request(  # noqa: S310 (checked above)
        f"{url}/v1/rest/query", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as reply:  # noqa: S310 (checked above)
        table = json.load(reply)["Tables"][0]
    names = [c["ColumnName"] for c in table["Columns"]]
    # An error in the middle of a result comes back as a row that is not a list.
    if not all(isinstance(row, list) for row in table["Rows"]):
        raise ValueError(f"the engine stopped partway: {table['Rows'][-1]}")
    return [dict(zip(names, row, strict=True)) for row in table["Rows"]]


def kql_alerts(query: str, events: Events, url: str) -> Alerts:
    return {(row["tenant"], row["subject"]) for row in kql_rows(query, events, url)}


def expected(log: str, rule: str) -> Alerts:
    return SCENARIOS[log][1].get(rule, set())


def main() -> int:
    url = os.environ.get("KUSTO_URL")
    wrong = 0
    print(f"{'rule':<30}{'log':<36}{'sigma':<7}{'kql' if url else 'kql (not run)'}")
    for rule in RULES:
        for log in SCENARIOS:
            events, want = load(log), expected(log, rule)
            results = [sigma_alerts(sigma_text(rule), events)]
            if url:
                results.append(kql_alerts(sentinel(rule)["query"], events, url))
            wrong += sum(got != want for got in results)
            if want or any(results):
                shown = "".join(f"{len(got)} {'ok' if got == want else 'NO':<5}" for got in results)
                print(f"{rule:<30}{log:<36}{shown}")
    print(f"\nEvery other pair found nothing, as it should. Wrong: {wrong}" if not wrong
          else f"\nWrong: {wrong}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
