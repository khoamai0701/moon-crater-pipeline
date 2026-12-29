import random

import scripts.strip_test as st
from detection_types import Detection
from matching import match_detections
from scripts.strip_test import Crater, cause, disagreements, is_join_bug, match, offset, real_lost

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
    left, right = border - 0.001, border + 0.001
    twice, none = disagreements([Crater(left, LAT, 40, 40, 0.9, (0, 0)), Crater(right, LAT, 40, 40, 0.9, (0, 1))])
    assert len(twice) == 1 and not none and cause(twice[0], []) == "tile border"
    twice, none = disagreements([Crater(right, LAT, 40, 40, 0.9, (0, 0)), Crater(left, LAT, 40, 40, 0.9, (0, 1))])
    assert not twice and len(none) == 2 and cause(none[0], []) == "tile border"


def lost_at_180():
    """Tiles 244 and 1 see the crater, its owner (tile 0) did not keep it."""
    raw = [Crater(179.99, LAT, 21, 21, 0.5, (0, 244)), Crater(179.99, LAT, 21, 21, 0.5, (0, 1))]
    twice, none = disagreements(raw)
    assert not twice and len(none) == 2
    return none[0]


def test_an_owner_that_just_misses_is_not_a_join_bug():
    for size, confidence in ((21, 0.29), (19.6, 0.7)):
        why = cause(lost_at_180(), [Crater(179.99, LAT, size, size, confidence, (0, 0))])
        assert "just missed" in why and not is_join_bug(why)


def test_an_owner_that_saw_it_well_is_a_join_bug():
    assert is_join_bug(cause(lost_at_180(), [Crater(179.99, LAT, 21, 21, 0.5, (0, 0))]))


def test_an_owner_that_saw_nothing_is_unexplained():
    assert cause(lost_at_180(), []).startswith("UNEXPLAINED")


def test_two_owners_for_one_spot_is_a_join_bug(monkeypatch):
    monkeypatch.setattr(Crater, "kept", True)
    twice, _ = disagreements([Crater(180, LAT, 40, 40, 0.9, (0, 244)), Crater(-180, LAT, 40, 40, 0.9, (0, 0))])
    assert is_join_bug(cause(twice[0], []))


def test_only_real_craters_missing_from_the_result_count_as_lost():
    lost_case = lost_at_180()
    catalog = [Crater(-179.99, LAT, 21, 21), Crater(179.99, LAT, 21, 21), Crater(10, LAT, 21, 21)]
    assert real_lost([lost_case], catalog, hit=set()) == {1}
    assert real_lost([lost_case], catalog, hit={1}) == set()
