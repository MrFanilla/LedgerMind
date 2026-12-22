"""Load a data source, run the agents on it, and return results for the page."""

from ledgermind.database import DATABASE_FILE, connect
from ledgermind.load import AlreadyLoaded, load_source
from ledgermind.pipeline import run_agents
from ledgermind.report import page_results


def review_source(source, database_file=DATABASE_FILE):
    try:
        import_id = load_source(source, database_file).import_id
    except AlreadyLoaded as existing:
        # The same file again: review the copy that is already saved.
        import_id = existing.import_id
    connection = connect(database_file)
    try:
        return page_results(connection, run_agents(connection, import_id))
    finally:
        connection.close()
