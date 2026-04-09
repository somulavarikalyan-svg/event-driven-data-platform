from services.worker.common import EventRepository, process_message


class FakeCursor:
    def __init__(self, rowcount):
        self.rowcount = rowcount

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params):
        assert "ON CONFLICT (event_id) DO NOTHING" in query
        assert params[0] == "evt-1"


class FakeConn:
    def __init__(self, rowcount):
        self.rowcount = rowcount
        self.committed = False

    def cursor(self):
        return FakeCursor(self.rowcount)

    def commit(self):
        self.committed = True


def test_process_message_invalid_json_returns_none():
    assert process_message(b"not-json") is None


def test_insert_event_reports_inserted_true():
    conn = FakeConn(rowcount=1)
    repo = EventRepository(lambda: conn)
    inserted = repo.insert_event(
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
        event_id="evt-1",
        event_type="signup",
        payload={"a": 1},
        created_at="2026-03-05T00:00:00+00:00",
    )
    assert inserted is False
    assert conn.committed is True
