import random

import scripts.strip_test as st
from detection_types import Detection
from matching import match_detections
from scripts.strip_test import Crater, disagreements, is_join_bug, match, offset

LAT = 44.3


def test_offset_goes_the_short_way_over_180():
    dx, dy = offset(Crater(-179.99, LAT, 30, 30), Crater(179.99, LAT, 30, 30))
    assert 4 < dx < 5 and dy == 0


def test_match_agrees_with_match_detections():
    """On one flat patch, the same pairs count as hits as in matching.py."""
    rng = random.Random(3)
    scale = st.PX_PER_DEGREE * __import__("math").cos(__import__("math").radians(LAT))
    spots = [(rng.uniform(0, 400), rng.uniform(20, 60), rng.random()) for _ in range(120)]
    truth = [(rng.uniform(0, 400), rng.uniform(20, 60)) for _ in range(60)]
    box = lambda x, w: (x - w / 2, 100 - w / 2, x + w / 2, 100 + w / 2)
    old = match_detections([Detection(box(x, w), c) for x, w, c in spots], [box(x, w) for x, w in truth])
    new = match([Crater(x / scale, LAT, w, w, c) for x, w, c in spots], [Crater(x / scale, LAT, w, w) for x, w in truth])
    assert len(new) == len(old.hits) > 10


def test_a_crater_on_180_seen_by_three_tiles_is_fine():
    raw = [Crater(lon, LAT, 40, 40, 0.9, (0, col)) for lon, col in ((179.999, 244), (-180, 0), (-179.999, 1))]
    assert disagreements(raw) == ([], [])


def test_border_disagreements_are_found_but_are_not_join_bugs():
    border = 180 / 245 - 180  # between tiles 0 and 1
    raw = [Crater(border - 0.001, LAT, 40, 40, 0.9, (0, 0)), Crater(border + 0.001, LAT, 40, 40, 0.9, (0, 1))]
    twice, none = disagreements(raw)
    assert len(twice) == 1 and not none and not is_join_bug(twice[0])
    raw = [Crater(border + 0.001, LAT, 40, 40, 0.9, (0, 0)), Crater(border - 0.001, LAT, 40, 40, 0.9, (0, 1))]
    twice, none = disagreements(raw)
    assert not twice and len(none) == 2 and not is_join_bug(none[0])


def test_a_join_bug_is_recognized(monkeypatch):
    """Take the wrap out of owner(): the crater left of 180 is then kept by nobody."""
    real = st.owner
    monkeypatch.setattr(st, "owner", lambda lon, lat: (0, 245) if lon > 179.3 else real(lon, lat))
    raw = [Crater(179.9, LAT, 40, 40, 0.9, (0, 244)), Crater(179.9, LAT, 40, 40, 0.9, (0, 0))]
    twice, none = disagreements(raw)
    assert none and is_join_bug(none[0])
