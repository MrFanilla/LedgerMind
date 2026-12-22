"""Check that human decisions are saved, come back later, and reach the memo."""

import json
import shutil
import subprocess
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from ledgermind.database import PROJECT_FOLDER, connect
from ledgermind.decisions import DecisionError, save_decision
from ledgermind.review import review_source
from ledgermind.server import make_server
from ledgermind.sources.demo_source import DemoSource


@pytest.fixture
def database_file(tmp_path):
    return tmp_path / "test.db"


@pytest.fixture
def results(database_file):
    return review_source(DemoSource(), database_file)


def decisions_by_flag(results):
    return {
        (e["type"], e["invoice"]): e["decision"]["decision"]
        for e in results["exceptions"] + results["removed"]
        if e["decision"]
    }


def test_new_flags_have_no_decision(results):
    assert decisions_by_flag(results) == {}


def test_every_kind_of_decision_comes_back_in_a_later_run(results, database_file):
    first, second, third = results["exceptions"][:3]
    overruled = results["removed"][0]
    save_decision(first["id"], "Approved", database_file=database_file)
    save_decision(second["id"], "Rejected", database_file=database_file)
    save_decision(third["id"], "Edited", " Call the vendor first. ", database_file)
    save_decision(overruled["id"], "Approved", database_file=database_file)

    # Reviewing again opens the database afresh, as restarting LedgerMind does.
    later = review_source(DemoSource(), database_file)

    assert [e["decision"] and e["decision"]["decision"] for e in later["exceptions"][:4]] == [
        "Approved",
        "Rejected",
        "Edited",
        None,
    ]
    assert later["exceptions"][2]["decision"]["note"] == "Call the vendor first."
    assert later["removed"][0]["decision"]["decision"] == "Approved"
    assert len(decisions_by_flag(later)) == 4


def test_a_decision_applies_to_one_flag_even_if_the_invoice_has_two(results, database_file):
    types_by_invoice = {}
    for flag in results["exceptions"]:
        types_by_invoice.setdefault((flag["vendor"], flag["invoice"]), []).append(flag)
    two_flags = next(flags for flags in types_by_invoice.values() if len(flags) == 2)
    save_decision(two_flags[0]["id"], "Approved", database_file=database_file)
    assert len(decisions_by_flag(review_source(DemoSource(), database_file))) == 1


def test_changing_your_mind_shows_the_newest_and_keeps_the_history(results, database_file):
    flag = results["exceptions"][0]
    save_decision(flag["id"], "Approved", database_file=database_file)
    later = review_source(DemoSource(), database_file)
    save_decision(later["exceptions"][0]["id"], "Rejected", database_file=database_file)

    newest = review_source(DemoSource(), database_file)["exceptions"][0]["decision"]["decision"]
    connection = connect(database_file)
    history = [row["decision"] for row in connection.execute("SELECT decision FROM reviews ORDER BY review_id")]
    connection.close()
    assert newest == "Rejected"
    assert history == ["Approved", "Rejected"]


def test_an_old_decision_is_not_reused_when_the_evidence_changes(results, database_file):
    save_decision(results["exceptions"][0]["id"], "Approved", database_file=database_file)
    connection = connect(database_file)
    with connection:  # as if a rule change had produced different evidence
        connection.execute("UPDATE exceptions SET evidence = 'Older evidence'")
    connection.close()
    assert decisions_by_flag(review_source(DemoSource(), database_file)) == {}


@pytest.mark.parametrize(
    "exception_id, decision, note",
    [(1, "Paid", ""), (999_999, "Approved", ""), (1, "Edited", "  "), ("1", "Approved", ""), (1, "Edited", None)],
)
def test_invalid_decisions_are_refused(results, database_file, exception_id, decision, note):
    with pytest.raises(DecisionError):
        save_decision(exception_id, decision, note, database_file)
    connection = connect(database_file)
    assert connection.execute("SELECT COUNT(*) FROM reviews").fetchone()[0] == 0
    connection.close()


def post(server, path, data):
    request = Request(
        f"http://127.0.0.1:{server.server_port}{path}",
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    return json.load(urlopen(request))


def running_server(database_file):
    server = make_server(0, database_file)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_decisions_survive_a_server_restart(database_file):
    server = running_server(database_file)
    flag = post(server, "/demo", {})["exceptions"][0]
    post(server, "/decision", {"id": flag["id"], "decision": "Approved", "note": ""})
    server.shutdown()
    server.server_close()

    server = running_server(database_file)
    try:
        assert post(server, "/demo", {})["exceptions"][0]["decision"]["decision"] == "Approved"
        for bad in ({"id": flag["id"]}, [], {"id": flag["id"], "decision": "Paid", "note": ""}):
            with pytest.raises(HTTPError, match="400"):
                post(server, "/decision", bad)
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(shutil.which("node") is None, reason="checking the memo text needs Node.js")
@pytest.mark.parametrize("saved", [True, False])
def test_the_memo_lists_every_decision(results, database_file, saved):
    approved, rejected, edited = results["exceptions"][:3]
    save_decision(approved["id"], "Approved", database_file=database_file)
    save_decision(rejected["id"], "Rejected", database_file=database_file)
    save_decision(edited["id"], "Edited", "Call the vendor first.", database_file)
    save_decision(results["removed"][0]["id"], "Approved", database_file=database_file)
    later = review_source(DemoSource(), database_file)
    decisions = {e["id"]: e["decision"] for e in later["exceptions"] + later["removed"] if e["decision"]}

    script = (PROJECT_FOLDER / "memo.js").read_text(encoding="utf-8") + (
        "\nconst [results, decisions, saved] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
        "\nprocess.stdout.write(memoText(results, decisions, saved));"
    )
    memo = subprocess.run(
        ["node", "-e", script],
        input=json.dumps([later, decisions, saved]),
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout

    assert f"- Approved: {approved['type']}, {approved['invoice']}, {approved['vendor']}" in memo
    assert f"- Rejected: {rejected['type']}, {rejected['invoice']}, {rejected['vendor']}" in memo
    assert "New action: Call the vendor first." in memo
    assert "(The Skeptic Agent had removed this flag.)" in memo
    assert "Still waiting for a decision: 81 of 84." in memo
    assert ("They were not saved to the database." in memo) is not saved
