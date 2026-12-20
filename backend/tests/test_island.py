"""The island's shape maths (desktop/island.py): no screen needed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop"))
import island  # noqa: E402


def test_the_spring_ends_exactly_on_target_with_little_overshoot():
    frames = island.frames((200, 46), (440, 300))
    assert frames[-1] == (440, 300)
    assert all(196 <= w <= island.W and 46 <= h <= 306 for w, h in frames)
    back = island.frames((440, 300), (200, 46))
    assert back[-1] == (200, 46) and min(h for _, h in back) >= island.PILL_H


def test_the_shape_stays_centred_and_inside_the_window():
    assert island.size(9000, 9000) == (island.W, island.H_MAX)
    left, top, right, bottom, corner = island.region(200, 46, 1.5)
    assert (left, top, right, bottom, corner) == (180, 0, 481, 70, 69)


def test_it_is_kept_on_its_monitor_even_one_left_of_the_main_screen():
    second = (-1920, 0, 0, 1040)
    assert island.keep_inside(-2500, -40, 440, 46, second) == (-1920, 0)
    assert island.keep_inside(100, 2000, 440, 300, second) == (-440, 740)
