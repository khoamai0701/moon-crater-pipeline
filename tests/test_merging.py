from merging import STRIDE, TILE, to_region_box

SIZE = 2880


def box_at(cx, cy):
    return (cx - 10, cy - 10, cx + 10, cy + 10)


def test_center_of_tile_is_kept_and_moved():
    assert to_region_box(box_at(320, 320), 640, 960, SIZE) == (950, 1270, 970, 1290)


def test_margin_is_left_to_a_neighbor():
    assert to_region_box(box_at(100, 320), 640, 960, SIZE) is None
    assert to_region_box(box_at(320, 600), 640, 960, SIZE) is None


def test_left_and_top_edges_are_in_right_and_bottom_are_out():
    assert to_region_box(box_at(160, 160), 640, 960, SIZE) is not None
    assert to_region_box(box_at(480, 320), 640, 960, SIZE) is None
    assert to_region_box(box_at(320, 480), 640, 960, SIZE) is None


def test_border_tiles_own_out_to_the_border():
    assert to_region_box(box_at(20, 20), 0, 0, SIZE) is not None
    last = SIZE - TILE
    assert to_region_box(box_at(620, 620), last, last, SIZE) is not None


def test_every_point_has_exactly_one_owner():
    offsets = range(0, SIZE - TILE + 1, STRIDE)
    for point in (0, 5, 159, 160, 479, 480, 640, 1000, 2399, 2400, 2720, 2879):
        owners = [
            (x, y)
            for x in offsets
            for y in offsets
            if 0 <= point - x < TILE
            and 0 <= point - y < TILE
            and to_region_box(box_at(point - x, point - y), x, y, SIZE) is not None
        ]
        assert len(owners) == 1, (point, owners)
