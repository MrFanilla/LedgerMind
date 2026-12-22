"""Check the local server with real requests."""

import json
import threading
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

import pytest

from ledgermind.database import PROJECT_FOLDER
from ledgermind.load import load_source
from ledgermind.server import make_server
from ledgermind.sources.demo_source import DemoSource

SAMPLE = (PROJECT_FOLDER / "data" / "sample_upload.csv").read_bytes()


@pytest.fixture(scope="module")
def address(tmp_path_factory):
    database_file = tmp_path_factory.mktemp("server") / "test.db"
    load_source(DemoSource(), database_file)
    server = make_server(0, database_file)  # 0 picks any free port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def upload(address, content, name="sample.csv", content_type="text/csv"):
    request = Request(f"{address}/upload?name={quote(name)}", data=content, headers={"Content-Type": content_type})
    return json.load(urlopen(request))


def test_page_files_are_served(address):
    for path in ("/", "/app.js", "/styles.css", "/demo-results.js"):
        assert urlopen(address + path).status == 200


@pytest.mark.parametrize("path", ["/data/ledgermind.db", "/data/demo/answer_key.csv", "/../CLAUDE.md"])
def test_other_files_are_not_served(address, path):
    with pytest.raises(HTTPError, match="404"):
        urlopen(address + path)


def test_the_sample_file_is_reviewed_and_can_be_uploaded_again(address):
    first = upload(address, SAMPLE, "my file & more.csv")
    assert first["source"] == "my file & more.csv"
    assert {e["type"] for e in first["exceptions"]} == {
        "Repeated invoice number",
        "Over PO",
        "Possible duplicate",
        "No valid PO",
        "Total mismatch",
    }
    assert {e["invoice"] for e in first["removed"]} == {"WC-1028", "POS-1053"}
    assert len(first["set_aside"]) == 2
    again = upload(address, SAMPLE)
    assert [e["evidence"] for e in again["exceptions"]] == [e["evidence"] for e in first["exceptions"]]


def test_a_bad_file_gets_a_clear_message(address):
    with pytest.raises(HTTPError) as error:
        upload(address, b"vendor,amount\nA,5\n")
    assert error.value.code == 400
    assert "missing these columns" in json.load(error.value)["error"]


def test_other_websites_cannot_post_data(address):
    # Browsers allow other sites to send only simple types such as text/plain.
    with pytest.raises(HTTPError, match="404"):
        upload(address, SAMPLE, content_type="text/plain")
