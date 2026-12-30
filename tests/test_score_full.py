"""The fast search must give exactly the answers of strip_test.py, which compares everything with everything."""
import random

import pytest

import scripts.score_full as fast
import scripts.strip_test as slow
from band_tiles import STRIP_ROWS, tile_center, tiles_in_row
from scripts.strip_test import Crater


def crowd(seed: int) -> tuple[list[Crater], list[Crater]]:
    """Craters packed around the 180 line, each seen by several tiles, and a catalog of the same places."""
    rng, raw, catalog = random.Random(seed), [], []
    for _ in range(1500):
        lon, lat, size = (rng.uniform(178.5, 181.5) + 180) % 360 - 180, rng.uniform(43.6, 44.9), rng.choice([20, 22, 30, 60, 290])
        catalog.append(Crater(lon, lat, size, size))
        for _ in range(rng.randint(0, 3)):
            row = rng.choice((0, 1))
            col = rng.choice((0, 1, tiles_in_row(row) - 1))
            shift = lambda: rng.uniform(-size, size) / 1500
            raw.append(Crater((lon + shift() + 180) % 360 - 180, lat + shift(), size * rng.uniform(0.7, 1.4), size * rng.uniform(0.7, 1.4),
                              rng.choice([0.3, 0.5, rng.random()]), (row, col), rng.random() > 0.1))
    return raw, catalog


@pytest.mark.parametrize("seed", range(5))
def test_the_same_answers_as_the_slow_version(seed):
    raw, catalog = crowd(seed)
    pairs = slow.match(raw, catalog)
    assert len(pairs) > 100 and fast.match(raw, catalog) == pairs
    twice, none = slow.disagreements(raw)
    assert twice and none and fast.disagreements(raw, STRIP_ROWS) == (twice, none)
    hit = set(pairs.values())
    assert fast.real_lost(none, catalog, hit) == slow.real_lost(none, catalog, hit)


def test_nothing_to_compare_with():
    assert fast.match([Crater(*tile_center(0, 0), 30, 30)], []) == {}
