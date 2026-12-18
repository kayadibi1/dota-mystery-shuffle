import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import queue
import threading

import cv2
import numpy as np

import midway
import review
from patterns import screen, sequence
from tracker import Board, Tracker, SLOTS, CORNERS, SIZE, find_grid

VIDEO = midway.HERE / "video-20261218-084312.avi"
SAVED = midway.HERE / "round-20261218-084312.npz"


class RecordedShuffle(unittest.TestCase):
    def check_round(self, tracker):
        # Regression expectations for the captured Kunkka chapter only.
        self.assertEqual(tracker.waves, 7)
        self.assertFalse(tracker.uncertain.any())
        np.testing.assert_equal(tracker.order + 1,
            [1,7,2,16,6,5, 14,3,8,12,18,11, 22,9,10,4,24,15, 13,19,20,23,17,21])
        self.assertEqual(tracker.labels[tracker.order].tolist(),
            ("500 500 500 500 Tome 150 "
             "500 150 Tome 150 150 500 "
             "Life 150 Tome 500 150 150 "
             "500 500 Tome 500 500 500").split())

    @unittest.skipUnless(SAVED.is_file(), "local board recording unavailable")
    def test_saved_board(self):
        self.check_round(review.analyze(SAVED)[1])

    @unittest.skipUnless(VIDEO.is_file(), "local gameplay recording unavailable")
    def test_video_through_capture_worker(self):
        class ReplayScreen:
            source = "AVI"
            clock = 0.

            def __enter__(self):
                self.video = cv2.VideoCapture(str(VIDEO))
                self.initial = cv2.cvtColor(self.video.read()[1], cv2.COLOR_BGR2BGRA)
                return self

            def grab(self, region):
                l, t, r, b = region
                ok, frame = self.video.read()
                if not ok:
                    raise ValueError("Video ended")
                self.clock += 1/30
                return cv2.cvtColor(frame[t:b, l:r], cv2.COLOR_BGR2BGRA)

            def __exit__(self, *args):
                self.video.release()

        screen = ReplayScreen()
        events = queue.Queue()
        stop = threading.Event()
        stop.wait = lambda _: None
        with patch.object(midway.time, "perf_counter", lambda: screen.clock):
            midway.capture(events, stop, threading.Event(), None, False, lambda: screen)
        event, value = events.queue[-1]
        self.assertEqual(event, "result", str(value)[:100])
        self.check_round(value[1])


class Tests(unittest.TestCase):
    def test_fitting(self):
        for k in range(12):
            r = np.random.default_rng(k)
            d = r.uniform(90, 166)
            btm = d*r.uniform(1.04, 1.4)
            cy = r.uniform(310, 390)
            hh = 1.5*btm*r.uniform(.65, .94)
            cx = 640+r.uniform(-24, 24)
            pts = np.float32([[cx-2.5*d, cy-hh], [cx+2.5*d, cy-hh],
                              [cx+2.5*btm, cy+hh], [cx-2.5*btm, cy+hh]])
            np.testing.assert_allclose(find_grid(screen(pts, k)[0]), pts, atol=10)

    def test_fitting_under_banner(self):
        """The REMEMBER banner hides the top row; the grid must not slip a row down."""
        purple = cv2.cvtColor(np.uint8([[[128, 130, 70]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
        for k in range(12):
            r = np.random.default_rng(k)
            d = r.uniform(90, 166)
            btm = d*r.uniform(1.04, 1.4)
            cy = r.uniform(310, 390)
            hh = 1.5*btm*r.uniform(.65, .94)
            cx = 640+r.uniform(-24, 24)
            pts = np.float32([[cx-2.5*d, cy-hh], [cx+2.5*d, cy-hh],
                              [cx+2.5*btm, cy+hh], [cx-2.5*btm, cy+hh]])
            img = screen(pts, k)[0]
            pitch = (pts[3, 1]-pts[0, 1])/3
            cv2.rectangle(img, (int(pts[0, 0]-.6*d), int(pts[0, 1]-.45*pitch)),
                          (int(pts[1, 0]+.6*d), int(pts[0, 1]+.4*pitch)), purple, -1)
            np.testing.assert_allclose(find_grid(img), pts, atol=10)

    def test_blank(self):
        with self.assertRaises(ValueError):
            find_grid(np.zeros((720, 1280, 3), np.uint8))
        with self.assertRaises(ValueError):
            find_grid(np.full((720, 1280, 3), (30, 170, 229), np.uint8))

    def test_diagonal_low_fps(self):
        frame, floor, _ = screen()
        reveal = Board(frame).rectify(frame)
        for seed in range(6, 11):
            with self.subTest(seed=seed):
                tr = Tracker(reveal)
                for at, image, order, wave in sequence(floor, seed, 15, .32, .5, True):
                    tr.update(image, at)
                    if tr.waves == wave:
                        np.testing.assert_equal(tr.order, order)
                self.assertEqual(tr.waves, 7)

    def test_overlap(self):
        frame, floor, _ = screen()
        board = Board(frame)
        for options in [dict(bend=0), dict(fps=24, jitter=.5, diagonal=True),
                        dict(fps=60), dict(fps=15), dict(seed=9, jitter=.7)]:
            tr = Tracker(board.rectify(frame))
            for at, image, order, wave in sequence(floor, **options):
                tr.update(image, at)
                if tr.waves==wave:
                    np.testing.assert_equal(tr.order, order)
            self.assertTrue(tr.done)
            self.assertEqual(tr.waves, 7)

    def test_incomplete(self):
        frame, floor, _ = screen()
        board = Board(frame)
        tr = Tracker(board.rectify(frame))
        for at, image, order, wave in sequence(floor):
            if wave==2:
                break
            tr.update(image, at)
        tr.finish()
        self.assertEqual(tr.waves, 1)
        self.assertTrue(tr.uncertain.all())

    def test_animated_reveal_and_manual_grid(self):
        frame, floor, _ = screen()
        board = Board(frame, [[322, 135], [958, 135], [1065, 507], [215, 507]])
        reveal = board.rectify(frame)
        tr = Tracker(reveal)
        for k in range(90):
            shift = np.float32([[1, 0, 0], [0, 1, 4*np.sin(k/4)]])
            tr.update(cv2.warpAffine(reveal, shift, SIZE), k/30)
        self.assertIsNone(tr.template)
        for t, image, expected, wave in sequence(floor):
            tr.update(image, t+3)
        self.assertEqual(tr.waves, 7)
        np.testing.assert_equal(tr.order, expected)

    def test_force_boxes(self):
        frame, floor, _ = screen()
        board = Board(frame)
        tr = Tracker(board.rectify(frame))
        _, image, _, _ = next(sequence(floor))
        tr.update(image, .01, force=True)
        self.assertIsNotNone(tr.template)

    def test_lid_colours(self):
        """Normal graphics settings draw brass lids, low settings pale mauve ones."""
        lids = (SLOTS - [168, 120])*1.075 + [168, 110]
        for look, bgr in (("brass", (100, 150, 190)), ("pale", (94, 78, 90))):
            with self.subTest(look=look):
                image = np.full((SIZE[1], SIZE[0], 3), 20, np.uint8)
                for x, y in lids.astype(int):
                    cv2.rectangle(image, (x-9, y-7), (x+9, y+7), bgr, -1)
                tr = Tracker(image)
                tr.update(image, .2)
                tr.update(image, .35)
                self.assertIsNotNone(tr.lid_transform)
                self.assertEqual(tr.look, look)

    def test_capture_retries_grid(self):
        """A frame without a findable grid is followed by fresh frames, not an error."""
        frame, floor, _ = screen()
        good = cv2.cvtColor(frame, cv2.COLOR_BGR2BGRA)

        class FlakyScreen:
            source = "test"
            def __enter__(self):
                self.initial = np.zeros_like(good)
                self.frames = sequence(floor)
                return self

            def grab(self, region=None):
                if region is None:
                    return good
                _, image, self.expected, _ = next(self.frames)
                left, top, right, bottom = region
                matrix = cv2.getPerspectiveTransform(SLOTS[CORNERS],
                                np.float32(find_grid(frame) - [left, top]))
                return cv2.warpPerspective(cv2.cvtColor(image, cv2.COLOR_BGR2BGRA),
                                           matrix, (right-left, bottom-top))
            def __exit__(self, *args):
                pass

        events = queue.Queue()
        stop = threading.Event()
        stop.wait = lambda _: None
        force = threading.Event()
        force.set()
        device = FlakyScreen()
        with TemporaryDirectory() as tmp, patch.object(midway, "DATA", Path(tmp)):
            midway.capture(events, stop, force, None, False, lambda: device)
        kind, value = events.queue[-1]
        self.assertEqual(kind, 'result', str(value)[:120])
        self.assertEqual(value[1].waves, 7)

    def test_capture_4k_and_review(self):
        frame, floor, _ = screen()
        corners = np.float32([[322, 135], [958, 135], [1065, 507], [215, 507]])*3

        class FakeScreen:
            source = "test"
            clock = 0
            def __enter__(self):
                self.initial = cv2.cvtColor(cv2.resize(frame, (3840, 2160)), cv2.COLOR_BGR2BGRA)
                self.frames = sequence(floor)
                return self

            def grab(self, region):
                FakeScreen.clock, image, self.expected, _ = next(self.frames)
                left, top, right, bottom = region
                matrix = cv2.getPerspectiveTransform(SLOTS[CORNERS],
                                np.float32(corners - [left, top]))
                return cv2.warpPerspective(cv2.cvtColor(image, cv2.COLOR_BGR2BGRA),
                                            matrix, (right-left, bottom-top))
            def __exit__(self, *args):
                pass

        events = queue.Queue()
        stop = threading.Event()
        stop.wait = lambda _: None
        with TemporaryDirectory() as tmp, patch.object(midway, "DATA", Path(tmp)), \
             patch.object(midway.time, "perf_counter", lambda: FakeScreen.clock):
            device = FakeScreen()
            force = threading.Event()
            force.set()
            midway.capture(events, stop, force, None, True, lambda: device)
            kind, value = events.queue[-1]
            self.assertEqual(kind, 'result', str(value)[:120])
            self.assertEqual(value[1].waves, 7)
            np.testing.assert_equal(value[1].order, device.expected)
            path = next(Path(tmp).glob('*.npz'))
            with np.load(path) as data:
                np.testing.assert_equal(np.flatnonzero(data["forced"]), [0])
            _, tr = review.analyze(path)
            self.assertEqual(tr.waves, 7)
            np.testing.assert_equal(tr.order, device.expected)


if __name__ == "__main__":
    unittest.main()

