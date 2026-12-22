"""model.json: it must load, its id must change with any of its three parts, and a wrong file must be refused."""
import json
from dataclasses import replace

import pytest

import config
import live_model
from live_model import LiveModel, WeightsMismatch, fetch_weights, file_sha256, load_live_model, model_id


def test_the_committed_model_json_loads_and_config_reads_its_cutoff():
    live = load_live_model()
    assert live.imgsz == 640
    assert config.CONFIDENCE_CUTOFF == live.cutoff == 0.3


def write_variant(tmp_path, **changes):
    """A copy of the real model.json with some top-level fields changed or (None) removed."""
    raw = json.loads(live_model.MODEL_JSON.read_text())
    for key, value in changes.items():
        if value is None:
            del raw[key]
        else:
            raw[key] = value
    path = tmp_path / "model.json"
    path.write_text(json.dumps(raw))
    return path


@pytest.mark.parametrize("changes", [
    {"sha256": "abc"},
    {"sha256": "A" * 64},
    {"imgsz": 650},
    {"imgsz": 0},
    {"cutoff": 0},
    {"cutoff": 1.5},
    {"cutoff": "0.3"},
    {"sha256": None},
    {"val": {"f1": 0.7}},
])
def test_a_malformed_model_json_is_refused(tmp_path, changes):
    with pytest.raises(ValueError):
        load_live_model(write_variant(tmp_path, **changes))


def test_model_id_changes_with_the_hash_the_image_size_and_the_cutoff():
    live = load_live_model()
    base = model_id(live)
    assert model_id(live) == base
    assert model_id(replace(live, sha256="0" * 64)) != base
    assert model_id(replace(live, imgsz=960)) != base
    assert model_id(replace(live, cutoff=0.25)) != base
    assert model_id(replace(live, cutoff=0.301)) != model_id(replace(live, cutoff=0.3))


def test_fetch_weights_accepts_the_right_file_and_refuses_a_wrong_one(tmp_path):
    good = tmp_path / "good.pt"
    good.write_bytes(b"pretend weights")
    live = replace(load_live_model(), sha256=file_sha256(good))
    asked = {}

    def fake_download(repo, filename, revision):
        asked.update(repo=repo, filename=filename, revision=revision)
        return str(good)

    assert fetch_weights(live, download=fake_download) == str(good)
    assert asked == {"repo": live.repo, "filename": live.filename, "revision": live.revision}  # pinned commit

    good.write_bytes(b"pretend weights, but changed")
    with pytest.raises(WeightsMismatch):
        fetch_weights(live, download=fake_download)
