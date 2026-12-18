"""Generated test patterns for exercising the tracker without running Dota."""
import cv2
import numpy as np
from tracker import GRID, CORNERS, S, SLOTS, SIZE

def screen(corners=None, seed=1):
    if corners is None:
        corners = np.float32([[322, 135], [958, 135], [1065, 507], [215, 507]])
    mat = cv2.getPerspectiveTransform(SLOTS[CORNERS], np.float32(corners))
    rng = np.random.default_rng(seed)
    floor = rng.integers(28, 95, (90, 160, 3), dtype=np.uint8)
    floor = cv2.resize(floor, (1280, 720), interpolation=cv2.INTER_CUBIC)
    for _ in range(62):
        x, y = rng.integers([0, 0], [1280, 720])
        cv2.circle(floor, (x, y), int(rng.integers(1, 8)), (42, 160, 210), -1)
    img = floor.copy()
    prizes = np.array(['+1']+['+3']*4+['500']*12+['150']*7)
    rng.shuffle(prizes)
    for p, label in zip(cv2.perspectiveTransform(SLOTS[None], mat)[0], prizes):
        x, y = np.int32(p)
        color = {'+1':(110, 242, 109), '+3':(222, 129, 126)}.get(label, (28, 183, 253))
        r = 14 if label=='150' else 28
        cv2.circle(img, (x, y), r, color, -1)
        cv2.putText(img, label, (x-12, y+4), 0, .40, (20, 20, 20), 1, cv2.LINE_AA)
    return img, cv2.warpPerspective(floor, np.linalg.inv(mat), SIZE), prizes


def boxes(floor, pos, rng, jitter=0):
    img = floor.copy()
    for x, y in np.int32(np.round((pos+1)*S + rng.normal(0, jitter, pos.shape))):
        cv2.rectangle(img, (x-11, y-15), (x+11, y+15), (28, 22, 32), -1)
        cv2.rectangle(img, (x-10, y-14), (x+10, y+14), (35, 47, 151), -1)
        cv2.rectangle(img, (x-10, y-14), (x+10, y+14), (84, 191, 229), 2)
        cv2.line(img, (x-9, y+8), (x+9, y+8), (100, 166, 237), 2)
        cv2.circle(img, (x, y-3), 4, (204, 230, 255), -1)
    return img


def sequence(floor, seed=7, fps=30, bend=.32, jitter=0, diagonal=False):
    rng = np.random.default_rng(seed)
    elapsed = 0
    order = np.arange(24)
    for i in range(int(fps*.6)):
        elapsed += 1/fps
        yield elapsed, boxes(floor, GRID, rng, jitter), order, 0
    for wave in range(1, 8):
        pairs = [(i, j) for i in range(24) for j in range(i)
                 if np.linalg.norm(GRID[i]-GRID[j]) < (1.5 if diagonal else 1.1)]
        rng.shuffle(pairs)
        dst = np.arange(24)
        for i, j in pairs:
            if dst[i]==i and dst[j]==j:
                dst[i], dst[j] = j, i
                if (dst != np.arange(24)).sum() >= 18:
                    break
        order = order[dst]
        diff = GRID[dst]-GRID
        normal = diff[:, ::-1]*[1, -1]
        steps = round(fps*(1.05 if wave <= 3 else .34))
        for k in range(1, steps+1+round(fps*(.8 if wave<=3 else .2))):
            t = min(1, k/steps)
            pos = GRID + t*diff + bend*np.sin(np.pi*t)*normal
            elapsed += 1/fps
            yield elapsed, boxes(floor, pos, rng, jitter), order, wave
