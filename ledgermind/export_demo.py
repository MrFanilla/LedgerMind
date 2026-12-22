"""Run the agents on the demo dataset and save the results for the page.

    python3 -m ledgermind.export_demo

The page loads demo-results.js as an ordinary script, so the demo works by
opening index.html, with no server. Run this again after changing a rule.
"""

import json
import tempfile
from pathlib import Path

from ledgermind.database import PROJECT_FOLDER
from ledgermind.review import review_source
from ledgermind.sources.demo_source import DemoSource

RESULTS_FILE = PROJECT_FOLDER / "demo-results.js"


def demo_results_script():
    # A temporary database keeps uploaded files out of the demo results.
    with tempfile.TemporaryDirectory() as folder:
        results = review_source(DemoSource(), Path(folder) / "demo.db")
    return (
        "// Made by: python3 -m ledgermind.export_demo. Do not edit by hand.\n"
        f"const DEMO_RESULTS = {json.dumps(results, indent=1, ensure_ascii=False)};\n"
    )


if __name__ == "__main__":
    RESULTS_FILE.write_text(demo_results_script(), encoding="utf-8")
    print(f"Saved {RESULTS_FILE}")
