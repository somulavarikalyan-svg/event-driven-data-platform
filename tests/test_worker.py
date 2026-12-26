import pytest

from services.worker import common
from services.worker.common import EventRepository, process_message


@pytest.mark.parametrize(
    "password",
    [
        "space password",
        "single'quote",
        'double"quote',
        r"back\slash",
        "equals=sign",
        "special !@#$%^&*()[]{};:,.?<>",
    ],
)
def test_postgres_connection_factory_passes_credentials_as_keywords(
    monkeypatch, caplog, password
):
    connection = object()
    connect_args = {}

    def fake_connect(**kwargs):
        connect_args.update(kwargs)
        return connection

    monkeypatch.setattr(common.psycopg, "connect", fake_connect)
    factory = common.PostgresConnectionFactory(
        host="db.example",
        port="5432",
        db="events",
        user="event_user",
        password=password,
    )

    assert factory.connect() is connection
    assert connect_args == {
        "host": "db.example",
        "port": "5432",
        "dbname": "events",
        "user": "event_user",
        "password": password,
        "row_factory": common.dict_row,
    }
    assert password not in caplog.text


class FakeCursor:
    def __init__(self, rowcount):
        self.rowcount = rowcount

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params):
        assert "ON CONFLICT (organization_id, event_id) DO NOTHING" in query
        assert params[0] == "org-1"
        assert params[1] == "evt-1"


class FakeConn:
    def __init__(self, rowcount):
        self.rowcount = rowcount
        self.committed = False
        self.closed = False

    def cursor(self):
        return FakeCursor(self.rowcount)

    def commit(self):
        self.committed = True

    def close(self):
        self.closed = True


def test_process_message_invalid_json_returns_none():
    assert process_message(b"not-json") is None


def test_insert_event_reports_inserted_true():
    conn = FakeConn(rowcount=1)
    repo = EventRepository(lambda: conn)
    inserted = repo.insert_event(
        organization_id="org-1",
        event_id="evt-1",
        event_type="signup",
        payload={"a": 1},
        created_at="2026-03-05T00:00:00+00:00",
    )
    assert inserted is True
    assert conn.committed is True


def test_insert_event_reports_inserted_false_for_duplicate():
    conn = FakeConn(rowcount=0)
    repo = EventRepository(lambda: conn)
    inserted = repo.insert_event(
        organization_id="org-1",
        event_id="evt-1",
        event_type="signup",
        payload={"a": 1},
        created_at="2026-03-05T00:00:00+00:00",
    )
    assert inserted is False
    assert conn.committed is True
