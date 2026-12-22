"""Check S3 reading and its retries, against a small stand-in for S3 on this machine."""
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import psycopg
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import tile_source
import worker

BUSY = ClientError({"Error": {"Code": "SlowDown"}, "ResponseMetadata": {"HTTPStatusCode": 503}}, "GetObject")
MISSING = ClientError({"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "GetObject")
FORBIDDEN = ClientError({"Error": {"Code": "AccessDenied"}, "ResponseMetadata": {"HTTPStatusCode": 403}}, "GetObject")
OFFLINE = EndpointConnectionError(endpoint_url="https://example.invalid")


@pytest.fixture
def pauses(monkeypatch):
    """Record pauses instead of sleeping."""
    recorded = []
    monkeypatch.setattr(tile_source.time, "sleep", recorded.append)
    return recorded


def action(*outcomes):
    """A stand-in download: each call raises or returns the next outcome."""
    remaining = list(outcomes)

    def run():
        run.calls += 1
        outcome = remaining.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    run.calls = 0
    return run


def test_success_the_first_time_does_not_pause(pauses):
    download = action(b"tile")
    assert tile_source.with_retries(download) == b"tile"
    assert (download.calls, pauses) == (1, [])


def test_two_temporary_errors_then_success(pauses):
    download = action(BUSY, OFFLINE, b"tile")
    assert tile_source.with_retries(download) == b"tile"
    assert download.calls == 3
    assert pauses == [tile_source.PAUSE_SECONDS] * 2


def test_gives_up_after_three_tries_with_the_real_error(pauses):
    download = action(BUSY, BUSY, OFFLINE, b"too late")
    with pytest.raises(EndpointConnectionError):
        tile_source.with_retries(download)
    assert download.calls == 3
    assert len(pauses) == 2  # no pause after the last try


@pytest.mark.parametrize("error", [MISSING, FORBIDDEN, ValueError("a bug")])
def test_a_permanent_error_is_not_retried(pauses, error):
    download = action(error, b"never reached")
    with pytest.raises(type(error)):
        tile_source.with_retries(download)
    assert (download.calls, pauses) == (1, [])


@pytest.fixture
def fake_s3(monkeypatch):
    """A local web server that answers like S3. Set .files and .failures, read .gets."""

    class Handler(BaseHTTPRequestHandler):
        def answer(self, status: int, body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_HEAD(self):
            self.answer(server.bucket_status)

        def do_GET(self):
            server.gets.append(self.path)
            if server.failures:
                server.failures -= 1
                self.answer(503)
            elif self.path.split("?")[0] in server.files:
                self.answer(200, server.files[self.path.split("?")[0]])
            else:
                self.answer(404)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.files, server.failures, server.gets, server.bucket_status = {}, 0, [], 200
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("AWS_ENDPOINT_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-2")
    yield server
    server.shutdown()
    server.server_close()


def run_worker_on_one_tile(database, monkeypatch) -> tuple:
    """Run the real loop on one region tile. Returns (status, last_error, bytes detected on)."""
    seen = []
    monkeypatch.setattr(worker, "DATABASE_URL", database)
    monkeypatch.setattr(worker, "TILES_BUCKET", "tiles")
    monkeypatch.setattr(worker, "weights_path", lambda: "no-weights")
    monkeypatch.setattr(worker, "find_craters", lambda file, weights: seen.append(file.read_bytes()) or [])
    monkeypatch.setattr(sys, "argv", ["worker.py"])
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px, source_image, x_offset, y_offset)"
            " VALUES ('regions/r/x0000_y0000.png', 0, 0, 100, 'r', 0, 0)"
        )
        try:
            worker.main()
        finally:
            status, error = conn.execute("SELECT status, last_error FROM tiles").fetchone()
    return status, error, seen


def test_worker_reads_a_tile_from_s3_after_two_failures(database, fake_s3, pauses, monkeypatch):
    fake_s3.files["/tiles/regions/r/x0000_y0000.png"] = b"the tile"
    fake_s3.failures = 2
    assert run_worker_on_one_tile(database, monkeypatch) == ("done", None, [b"the tile"])
    assert len(fake_s3.gets) == 3  # boto3 adds no retries of its own


def test_worker_marks_a_missing_tile_failed(database, fake_s3, pauses, monkeypatch):
    status, error, seen = run_worker_on_one_tile(database, monkeypatch)
    assert (status, seen) == ("failed", [])
    assert "404" in error or "NoSuchKey" in error
    assert len(fake_s3.gets) == 1


def test_worker_without_bucket_access_refuses_to_start_and_leaves_tiles_alone(database, fake_s3, pauses, monkeypatch):
    fake_s3.bucket_status = 403
    with pytest.raises(SystemExit, match="refusing to start"):
        run_worker_on_one_tile(database, monkeypatch)
    with psycopg.connect(database) as conn:
        assert conn.execute("SELECT status, attempts FROM tiles").fetchone() == ("pending", 0)
