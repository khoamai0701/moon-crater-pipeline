from size_floor import passes_size_floor


def box(width: float, height: float) -> tuple[float, float, float, float]:
    """A box with its top-left corner at (100, 100)."""
    return (100, 100, 100 + width, 100 + height)


def test_a_30_by_30_box_is_kept():
    assert passes_size_floor(box(30, 30)) is True


def test_a_15_by_15_box_is_dropped():
    assert passes_size_floor(box(15, 15)) is False


def test_a_crater_sliced_by_the_tile_edge_is_kept_by_its_long_side():
    # 15 wide, 30 tall: one side is short because the tile ends, but the crater is big.
    assert passes_size_floor(box(15, 30)) is True


def test_a_box_of_exactly_20_is_kept():
    assert passes_size_floor(box(20, 20)) is True


def test_the_floor_can_be_changed():
    assert passes_size_floor(box(30, 30), min_px=40) is False
