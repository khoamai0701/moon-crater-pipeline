"""The backup loop, with a pretend database and a pretend S3. Needs no Docker and no AWS."""
import subprocess

import pytest

import scripts.backup_loop as backup


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """An empty backup folder, and a pretend dump that writes a small file."""
    monkeypatch.setattr(backup, "FOLDER", tmp_path)
    monkeypatch.setattr(backup, "dump", lambda file: file.write_bytes(b"all the results"))
    return tmp_path


def fail(*args):
    raise subprocess.CalledProcessError(1, "a pretend command")


def test_the_local_copy_is_deleted_after_the_upload(folder, monkeypatch):
    uploaded = []
    monkeypatch.setattr(backup, "upload", lambda file: uploaded.append(file.read_bytes()))
    backup.back_up()
    assert uploaded == [b"all the results"]  # the file was still there during the upload
    assert list(folder.iterdir()) == []


def test_a_failed_upload_keeps_the_local_copy(folder, monkeypatch):
    monkeypatch.setattr(backup, "upload", fail)
    with pytest.raises(subprocess.CalledProcessError):
        backup.back_up()
    files = list(folder.iterdir())
    assert len(files) == 1
    assert files[0].read_bytes() == b"all the results"


def test_a_failed_dump_uploads_nothing(folder, monkeypatch):
    uploaded = []
    monkeypatch.setattr(backup, "dump", fail)
    monkeypatch.setattr(backup, "upload", uploaded.append)
    with pytest.raises(subprocess.CalledProcessError):
        backup.back_up()
    assert uploaded == []


def test_a_failure_is_loud_and_the_loop_continues_to_a_final_backup(monkeypatch, capsys):
    finished = iter([False, False, True, True])
    results = iter([None, fail, fail, None])  # the final backup fails once too
    pauses = []

    def pretend_backup():
        result = next(results)
        if result:
            result()

    monkeypatch.setenv("TILES_BUCKET", "pretend")
    monkeypatch.setattr(backup, "run_finished", lambda: next(finished))
    monkeypatch.setattr(backup, "back_up", pretend_backup)
    monkeypatch.setattr(backup.time, "sleep", pauses.append)
    backup.main()
    assert next(results, "used up") == "used up"
    assert pauses == [300, 300, 300]
    assert capsys.readouterr().err.count("BACKUP FAILED") == 2


def test_no_bucket_is_an_error(monkeypatch):
    monkeypatch.delenv("TILES_BUCKET", raising=False)
    with pytest.raises(SystemExit, match="TILES_BUCKET"):
        backup.main()
