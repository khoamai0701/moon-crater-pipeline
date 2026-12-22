"""F1 from per-tile counts, and the paired bootstrap over tiles.

A tile's counts are (hits, detections, labels). Everything here works on arrays of those
counts, one row per tile, so it needs no model and no images.
"""
from __future__ import annotations

import numpy as np


def f1_from_totals(totals: np.ndarray) -> np.ndarray:
    """F1 from summed counts. Precision = hits/detections and recall = hits/labels,
    so F1 = 2PR/(P+R) simplifies to 2*hits / (detections + labels)."""
    hits, detections, labels = totals[..., 0], totals[..., 1], totals[..., 2]
    return 2 * hits / (detections + labels)


def paired_bootstrap(counts_a: np.ndarray, counts_b: np.ndarray, resamples: int = 1000, seed: int = 0):
    """F1 of A and of B on each of `resamples` draws of tiles with replacement.

    One set of tile numbers is used for BOTH sides, which is what makes it "paired": a hard
    tile is hard for both, so its difficulty cancels in the difference. Returns
    (f1_a_draws, f1_b_draws); the F1 difference per draw is their subtraction.
    """
    rng = np.random.default_rng(seed)
    n_tiles = len(counts_a)
    draws = rng.integers(0, n_tiles, size=(resamples, n_tiles))  # tiles with replacement
    return f1_from_totals(counts_a[draws].sum(axis=1)), f1_from_totals(counts_b[draws].sum(axis=1))
