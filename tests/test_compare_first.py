"""The match rule for the first 494 tiles. Needs no database."""
from scripts.compare_first import compare

CLEAR = ([100.0, 100.0, 150.0, 150.0], 0.8)
FAINT = ([300.0, 300.0, 330.0, 330.0], 0.30005)


def test_a_match():
    tiny_noise = ([100.0001, 100.0, 150.0, 149.9999], 0.800003)
    assert compare([CLEAR, FAINT], [FAINT, tiny_noise]) == ([], [], [])

    near_tie = ([99.4, 100.0, 150.5, 150.6], 0.800002)
    swapped, borderline, wrong = compare([CLEAR, FAINT], [near_tie])
    assert (len(swapped), len(borderline), len(wrong)) == (1, 1, 0)  # both are allowed, and listed


def test_not_a_match():
    def wrong(aws):
        return len(compare([CLEAR], aws)[2])

    assert wrong([]) == 1                                              # a clear crater is gone
    assert wrong([CLEAR, ([300.0, 300.0, 330.0, 330.0], 0.3002)]) == 1  # an extra one, too far above the cutoff
    assert wrong([([100.0, 100.0, 150.0, 150.0], 0.801)]) == 2          # same box, other score
    assert wrong([([120.0, 100.0, 170.0, 150.0], 0.8)]) == 2            # same score, other place
