"""Board pictures: placement, sizing, camera check. No windows are opened."""
import queue
import threading
import unittest

import cv2
import numpy as np

import midway
import overlay
from patterns import screen
from tracker import Board, Tracker, SLOTS, CORNERS, project


def texture(seed=3, size=(360, 640)):
    rng = np.random.default_rng(seed)
    small = rng.integers(0, 255, (size[0]//8, size[1]//8, 3), dtype=np.uint8)
    return cv2.cvtColor(cv2.resize(small, size[::-1], interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2BGRA)


class BoardPictures(unittest.TestCase):
    def test_box_centers_land_on_screen_boxes(self):
        frame, _, _ = screen()
        corners = np.float32([[322, 135], [958, 135], [1065, 507], [215, 507]])
        board = Board(frame, corners)
        points = project(Tracker(board.rectify(frame)).box_centers(), np.linalg.inv(board.matrix))
        expected = cv2.perspectiveTransform(SLOTS[None], cv2.getPerspectiveTransform(SLOTS[CORNERS], corners))[0]
        np.testing.assert_allclose(points, expected, atol=.5)

    def test_layout_sizes_follow_prize_and_spacing(self):
        corners = np.float32([[322, 135], [958, 135], [1065, 507], [215, 507]])
        points = cv2.perspectiveTransform(SLOTS[None], cv2.getPerspectiveTransform(SLOTS[CORNERS], corners))[0]
        labels = ["Life", "Tome", "500", "150", "?", "500"] + ["500"]*18
        entries = overlay.layout(points, labels)
        sides = [side for _, _, side, _ in entries]
        self.assertGreater(sides[0], sides[2])
        self.assertGreater(sides[2], sides[3])
        self.assertGreater(sides[18+2], sides[2])   # nearer rows are drawn larger
        np.testing.assert_allclose([e[:2] for e in entries], points)

    def test_badge_is_opaque_square(self):
        sprites = overlay.load_sprites()
        self.assertEqual(set(sprites), {"Life", "Tome", "500", "150"})
        for label in ("Life", "Tome", "500", "150", "?"):
            image = np.array(overlay.badge(label, 77, sprites))
            self.assertEqual(image.shape, (77, 77, 3))
            self.assertFalse((image == (1, 2, 3)).all(2).any())   # never the transparent key colour

    def test_camera_still(self):
        view = texture()
        ref = overlay.thumbnail(view)
        covered = view.copy()
        cv2.rectangle(covered, (200, 100), (300, 220), (40, 40, 40, 255), -1)   # a hero walks over
        panned = np.roll(view, 24, axis=1)
        zoomed = cv2.resize(view[18:-18, 32:-32], view.shape[1::-1])
        self.assertTrue(overlay.camera_still(ref, overlay.thumbnail(view)))
        self.assertTrue(overlay.camera_still(ref, overlay.thumbnail(covered)))
        self.assertFalse(overlay.camera_still(ref, overlay.thumbnail(panned)))
        self.assertFalse(overlay.camera_still(ref, overlay.thumbnail(zoomed)))

    def test_follow_camera_hides_and_expires(self):
        view = texture()
        moved = np.roll(view, 40, axis=0)

        class Device:
            frames = [view, view, moved, moved, view]

            def grab(self, region):
                if not self.frames:
                    raise RuntimeError("no more frames")
                return self.frames.pop(0)

        events = queue.Queue()
        stop = threading.Event()
        stop.wait = lambda _: False
        midway.follow_camera(Device(), None, overlay.thumbnail(view), events, stop)
        self.assertEqual(list(events.queue), [("camera", False), ("camera", True), ("expire", None)])

    def test_new_round_does_not_expire(self):
        class Device:
            def grab(self, region):
                raise AssertionError("not reached")

        events = queue.Queue()
        stop = threading.Event()
        stop.set()
        midway.follow_camera(Device(), None, overlay.thumbnail(texture()), events, stop)
        self.assertTrue(events.empty())


if __name__ == "__main__":
    unittest.main()
