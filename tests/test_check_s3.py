"""The check of the uploaded tiles, with a pretend S3. Needs no AWS."""
from pathlib import Path

import pytest

import scripts.check_s3 as check

NAMES = [f"full_tiles/r00_c{col:03d}.png" for col in range(30)]


@pytest.fixture
def s3(tmp_path, monkeypatch):
    """30 local tiles, and a pretend S3 that starts with the same ones: {name: contents}."""
    stored = {name: f"tile {name}".encode() for name in NAMES}
    for name, data in stored.items():
        (tmp_path / Path(name).name).write_bytes(data)
    monkeypatch.setenv("TILES_BUCKET", "pretend")
    monkeypatch.setattr(check, "FULL", tmp_path)
    monkeypatch.setattr(check, "expected_tiles", lambda: [{"image_path": name} for name in NAMES])
    monkeypatch.setattr(check, "sizes_in_s3", lambda bucket: {name: len(data) for name, data in stored.items()})
    monkeypatch.setattr(check, "download", lambda bucket, name, file: file.write_bytes(stored[name]))
    return stored


def test_a_complete_upload_passes(s3, capsys):
    check.main()
    assert "PASS" in capsys.readouterr().out


def test_a_missing_tile(s3):
    del s3[NAMES[3]]
    with pytest.raises(SystemExit, match="1 tiles missing"):
        check.main()


def test_an_extra_file(s3):
    s3["full_tiles/r00_c000 2.png"] = b"a copy"
    with pytest.raises(SystemExit, match="1 unexpected"):
        check.main()


def test_a_tile_with_another_size(s3):
    s3[NAMES[3]] += b"!"
    with pytest.raises(SystemExit, match="another size"):
        check.main()


def test_a_damaged_tile_of_the_right_size(s3, monkeypatch):
    monkeypatch.setattr(check, "SAMPLE", len(NAMES))
    s3[NAMES[3]] = s3[NAMES[3]][::-1]
    with pytest.raises(SystemExit, match="damaged"):
        check.main()
