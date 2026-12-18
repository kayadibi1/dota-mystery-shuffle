"""Geometry, box observations and pairwise shuffle inference. All images are BGR."""
from dataclasses import dataclass
import cv2
import networkx as nx
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

COLS, ROWS = 6, 4
N = COLS * ROWS
S = 48
GRID = np.float32([(x, y) for y in range(ROWS) for x in range(COLS)])
CORNERS = [0, 5, 23, 18]
SLOTS = (GRID + 1) * S
SIZE = (7*S, 5*S)
WAVES = 7


def project(points, matrix):
    return cv2.perspectiveTransform(np.float32(points)[None], matrix)[0]


def validate(corners, shape):
    pts = np.float32(corners)
    h, w = shape[:2]
    if (pts.shape != (4, 2) or not np.isfinite(pts).all() or
            not cv2.isContourConvex(pts) or
            not (pts[0, 0] < pts[1, 0] and pts[0, 1] < pts[3, 1]) or
            cv2.contourArea(pts) < h*h*.045 or
            np.any(pts < 0) or np.any(pts >= [w, h])):
        raise ValueError("Mark the four corner item centers clockwise from top left.")
    return pts


def find_grid(frame):
    """Fit a perspective lattice to gold-colored pixels, allowing five non-coins."""
    h, w = frame.shape[:2]
    # The default camera has a fixed field of view. Validate the plate pattern
    # underneath the items even when the REMEMBER banner masks the first row.
    standard = (np.float32([[-265,122],[265,122],[362,410],[-362,410]]) *
                (h/720) + np.float32([w/2, 0]))
    if standard[:, 0].min() >= 0:
        warp = cv2.getPerspectiveTransform(standard, SLOTS[CORNERS])
        sample = cv2.cvtColor(cv2.warpPerspective(frame, warp, SIZE), cv2.COLOR_BGR2HSV)
        plates = cv2.inRange(sample, (7,60,55), (27,219,185))
        avg = cv2.boxFilter(plates, -1, (13,9))
        x, y = SLOTS.astype(int).T
        coins = cv2.inRange(sample, (10,70,165), (39,255,255))
        bright = cv2.boxFilter(coins, -1, (21,21))
        if ((avg[y+8,x] > 35).sum() >= 17 and np.median(avg[y+8,x]) > 60
                and np.median(avg[y+8,x+22]) < 24 and (bright[y,x] > 8).sum() >= 8):
            return standard
    H, W = 480, round(480*w/h)
    img = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    gold = cv2.inRange(hsv, (9, 93, 146), (37, 255, 255))
    # A small coin should score almost as well as a large one.
    density = cv2.GaussianBlur(gold, (0, 0), 4).astype(np.float32)
    heat = cv2.GaussianBlur(np.minimum(density/70, 1), (0, 0), 4)
    # Estimate the row pitch independently at every height. Then score all
    # four rows together, with perspective spacing from near and far widths.
    best = (-1, None)
    yy = np.arange(36, H-24, 3)
    pitches = np.arange(40, min(158, (W-30)//5), 2)
    if not len(pitches):
        raise ValueError("Use a landscape screen.")
    top, d, ratio, aspect = np.meshgrid(np.arange(54, 213, 6),
        pitches[pitches <= 126], np.arange(1., 1.51, .05),
        np.arange(.58, 1.07, .045), indexing="ij")
    bottom = top + 3*d*ratio*aspect
    keep = (bottom < 444) & (bottom > 231) & (d*ratio <= pitches[-1])
    top, bottom, d, ratio = [v[keep] for v in (top, bottom, d, ratio)]
    rows = np.arange(4)[:, None]/3
    t = rows/(ratio*(1-rows)+rows)
    iy = np.rint((top+t*(bottom-top)-yy[0])/3).astype(int)
    ix = np.rint((d*(1+t*(ratio-1))-pitches[0])/2).astype(int)
    for cx in np.arange(W//2-24, W//2+25, 4):
        xs = np.rint(cx + pitches[:, None]*(np.arange(6)-2.5)).astype(int)
        scores = heat[yy[:, None, None], np.clip(xs, 0, W-1)].sum(2)
        totals = scores[iy, ix].sum(0) - .012*abs(cx-W/2)
        k = totals.argmax()
        if totals[k] > best[0]:
            a, b = d[k]*2.5, d[k]*ratio[k]*2.5
            best = totals[k], np.float32([[cx-a, top[k]], [cx+a, top[k]],
                                        [cx+b, bottom[k]], [cx-b, bottom[k]]])
    if best[1] is None:
        raise ValueError("Grid not found. Mark the corners.")
    mat = cv2.getPerspectiveTransform(GRID[CORNERS], best[1])
    # Refine centers from the original mask, excluding outliers such as HUD gold.
    for _ in range(3):
        pts = project(GRID, mat)
        src, dst = [], []
        for g, (x, y) in zip(GRID, pts):
            r = round(np.linalg.norm(pts[1]-pts[0])*.24)
            l, u = max(0, round(x)-r), max(0, round(y)-r)
            m = cv2.moments(gold[u:round(y)+r+1, l:round(x)+r+1], True)
            if m['m00'] >= max(10, .07*r*r):
                src.append(g)
                dst.append([l+m['m10']/m['m00'], u+m['m01']/m['m00']])
        if len(src) < 13:
            raise ValueError("Too few coins found. Mark the corners.")
        fit, inliers = cv2.findHomography(np.float32(src), np.float32(dst), cv2.RANSAC, r*.48)
        if fit is None or inliers.sum() < 12:
            raise ValueError("Grid uncertain. Mark the corners.")
        mat = fit
    # A gold-coloured floor or HUD can satisfy the centroid test everywhere.
    # Verify that fitted centers stand out from the gaps between rewards.
    mids = GRID[GRID[:, 0] < COLS-1] + [.5, 0]
    def response(points, fit, image=heat):
        x, y = project(points, fit).round().astype(int).T
        return image[y.clip(0, H-1), x.clip(0, W-1)]
    # The REMEMBER banner can hide the whole top row, and then a lattice one row
    # too low fits the visible rows as well. Count a top row under the banner
    # as full, and move up a row when that finds as many items or more. The
    # banner spans the row; scattered purple effects cover less than half.
    banner = cv2.blur(cv2.inRange(hsv, (118, 90, 35), (140, 175, 95)), (9, 9))/255
    band = np.float32([(x, 0) for x in np.linspace(-.25, COLS-.75, 23)])
    def support(fit):
        hidden = (response(band, fit, banner) > .1).mean() > .5
        return (response(GRID, fit) > .3).sum() + COLS*hidden
    up = mat @ np.float64([[1, 0, 0], [0, 1, -1], [0, 0, 1]])
    if support(up) >= support(mat):
        mat = up
    if response(GRID, mat).mean() - response(mids, mat).mean() < .12:
        raise ValueError("No distinct coin grid. Start during the reveal or mark the corners.")
    return validate(project(GRID[CORNERS], mat)*[w/W, h/H], frame.shape)


class Board:
    def __init__(self, frame, corners=None):
        self.corners = find_grid(frame) if corners is None else validate(corners, frame.shape)
        self.matrix = cv2.getPerspectiveTransform(self.corners, SLOTS[CORNERS])
        outline = project([[0, 0], [SIZE[0], 0], SIZE, [0, SIZE[1]]],
                          np.linalg.inv(self.matrix))
        x, y, w, h = cv2.boundingRect(outline)
        self.left, self.top = max(0, x), max(0, y)
        self.width = min(frame.shape[1], x+w) - self.left
        self.height = min(frame.shape[0], y+h) - self.top
        self.crop_matrix = self.matrix @ np.float64([[1, 0, self.left],
                                                    [0, 1, self.top], [0, 0, 1]])
        large = cv2.warpPerspective(frame, np.diag([2., 2., 1.]) @ self.matrix,
                                    (SIZE[0]*2, SIZE[1]*2))
        self.items = [large[y-44:y+44, x-44:x+44].copy()
                      for x, y in (SLOTS*2).astype(int)]

    def rectify(self, frame, cropped=False):
        return cv2.warpPerspective(frame, self.crop_matrix if cropped else self.matrix, SIZE)


def tiles(gray):
    return np.stack([gray[y-18:y+19, x-15:x+16] for x, y in SLOTS.astype(int)])


def similarity(samples, template):
    a = samples.reshape(N, -1).astype(np.float32)
    a -= a.mean(1, keepdims=True)
    b = np.float32(template).reshape(-1)
    b -= b.mean()
    return (a*b).sum(1) / (np.linalg.norm(a, axis=1)*np.linalg.norm(b)+1e-5)


def peaks(gray, template):
    heat = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
    maxima = cv2.dilate(heat, np.ones((23, 23), np.uint8))
    y, x = np.where((heat >= .39) & (heat == maxima))
    strengths = heat[y, x]
    best = strengths.argsort()[::-1][:40]
    return np.stack([x[best]+15, y[best]+18], axis=1)/S-1, strengths[best]


@dataclass
class Reading:
    time: float
    points: np.ndarray
    scores: np.ndarray


# Normal graphics settings draw brass lids; low settings draw pale mauve lids and
# coins with smaller highlights, so coins are counted from a lower brightness.
LIDS = {"brass": ((4, 32, 87), (28, 151, 255)), "pale": ((125, 15, 50), (179, 110, 170))}
COIN_BRIGHTNESS = {"brass": 194, "pale": 150}


def lid_peaks(image, look="brass"):
    # The broad lid stays visible as the narrower red panels rotate.
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    lid = cv2.inRange(hsv, *LIDS[look])
    heat = cv2.GaussianBlur(lid, (19, 19), 4)
    maxima = cv2.dilate(heat, np.ones((15, 15), np.uint8))
    y, x = np.where((heat == maxima) & (heat > 85))
    return np.float32([x, y]).T, heat[y, x]


def lid_grid(points, strengths):
    # The camera projects elevated lids higher and further apart than rewards.
    # Fit this second grid from the actual frame, independently of resolution.
    bright = points[strengths >= 119]
    if len(bright) < 20:
        return None
    expected = (SLOTS - [168, 120])*1.075 + [168, 110]
    a, b = linear_sum_assignment(cdist(expected, bright))
    fit, ok = cv2.findHomography(SLOTS[a], bright[b], cv2.RANSAC, 4)
    if fit is None or ok.sum() < 20:
        return None
    centers = project(SLOTS, fit)
    if np.max(np.linalg.norm(centers-expected, axis=1)) > 23:
        return None
    return centers


def resolve_lids(readings):
    # Two lids meeting in the middle can obscure each other. Each half of
    # their route still provides independent evidence of the exchanged pair.
    distance = cdist(GRID, GRID)
    i, j = np.where((distance > 0) & (distance <= 1.42))
    length = distance[i, j]
    axis = (GRID[j]-GRID[i])/length[:, None]
    scores = np.zeros(len(i))
    resting = np.zeros(N)
    for obs in readings:
        resting += (np.min(cdist(GRID, obs.points), axis=1, initial=10) < .095)
        offset = obs.points[None, :, :]-GRID[i, None, :]
        along = (offset*axis[:, None, :]).sum(2)
        across = (offset*axis[:, None, ::-1]*[1, -1]).sum(2)
        # Ignore resting positions and ambiguous centers of crossing diagonals.
        weight = np.exp(-.5*(across/.062)**2)*np.clip((along-.09)/.09, 0, 1)
        weight *= np.clip((.49*length[:, None]-along)/.09, 0, 1)
        scores += weight.max(axis=1, initial=0)
    votes = np.zeros((N, N))
    votes[i, j] = scores / (len(readings)*length)
    votes = (votes + votes.T)/2
    # A flash or a hero next to a stationary lid can imitate half a swap.
    # Weaken that hypothesis if we can still see a lid at either origin.
    raw_votes = votes
    moving = np.clip(1 - resting/len(readings), 0, 1)
    votes = votes * np.sqrt(np.minimum.outer(moving, moving))
    graph = nx.Graph()
    for a, b in zip(i, j):
        if a < b and votes[a, b] > .07:
            graph.add_edge(a, b, weight=votes[a, b]-.07)
    move = np.arange(N)
    pairs = sorted(nx.max_weight_matching(graph), key=lambda edge: -votes[edge])
    for a, b in pairs[:10]:
        move[a], move[b] = b, a
    chosen = raw_votes[np.arange(N), move]
    votes[np.arange(N), move] = 0
    alternative = votes.max(axis=1)
    risky = np.where(move == np.arange(N), alternative > .16,
                     (chosen < .17) | (chosen-alternative < .065))
    risky |= risky[move]
    if (move != np.arange(N)).sum() != 20 or np.max(np.diff([o.time for o in readings]), initial=0) > .18:
        risky[:] = True
    return move, risky


def follow(readings):
    """Predict through brief overlaps and reserve detections one-to-one."""
    pos = GRID.astype(float)
    vel = np.zeros_like(pos)
    lost = np.zeros(N)
    previous = readings[0].time
    path = []
    for obs in readings:
        dt = np.clip(abs(obs.time-previous), .005, .16)
        previous = obs.time
        prediction = pos + vel*dt
        # Curved diagonal swaps travel farther per frame than the straight
        # grid distance implies. Include the initial lateral speed at low FPS.
        gate = np.minimum(.8, .16+dt*6.0+lost*.95)
        costs = cdist(prediction, obs.points) + .14*(1-obs.scores)
        # Private dummy columns let a box go temporarily unseen.
        _, match = linear_sum_assignment(np.hstack([costs, np.tile(gate[:, None], (1, N))]))
        hit = match < len(obs.points)
        residual = obs.points[match[hit]]-prediction[hit]
        if path:
            vel[hit] += .48*residual/(max(dt, .016) + lost[hit, None])
        vel[~hit] *= np.exp(-dt*3)
        pos = prediction
        pos[hit] += .94*residual
        lost += dt
        lost[hit] = 0
        path.append(pos.copy())
    return np.array(path)


def resolve(readings):
    """Compare trajectories in both directions, then solve disjoint pair swaps."""
    forward = follow(readings)
    reverse = follow(readings[::-1])[::-1]
    end = cdist(forward[-1], GRID)
    start = cdist(GRID, reverse[0])
    errors = np.mean([np.minimum(cdist(f, r), 1.6) for f, r in zip(forward, reverse)], axis=0)
    cost = .5*(np.minimum(end, 2)+np.minimum(start, 2)) + errors
    cost = (cost+cost.T)/2
    # A vacant origin strongly suggests a swap even if the objects overlapped.
    vacancy = np.mean([np.min(cdist(GRID, o.points), axis=1, initial=10) > .18
                       for o in readings], axis=0)
    diag = np.diag(cost) + np.clip((vacancy-.12)*2, 0, .85)
    graph = nx.Graph()
    for i in range(N):
        for j in range(i):
            gain = diag[i]+diag[j]-2*cost[i, j]
            if gain > .02:
                graph.add_edge(i, j, weight=float(gain))
    move = np.arange(N)
    for i, j in nx.max_weight_matching(graph):
        move[i], move[j] = j, i
    err = cost[np.arange(N), move]
    risky = (err > .42) | ((move == np.arange(N)) & (vacancy > .20))
    risky |= risky[move]
    if np.max(np.diff([o.time for o in readings]), initial=0) > .18:
        risky[:] = True
    return move, risky


def reward_evidence(image, look="brass"):
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    gold = cv2.inRange(hsv, (10,85,COIN_BRIGHTNESS[look]), (35,255,255))
    red = cv2.inRange(hsv, (0,141,131), (6,255,255)) | cv2.inRange(hsv, (172,141,131), (180,255,255))
    blue = cv2.inRange(hsv, (99,136,79), (129,255,255))
    x, y = SLOTS.astype(int).T
    def count(mask, side):
        return cv2.boxFilter(mask, cv2.CV_32F, (side,side), normalize=False)[y,x]/255
    light = cv2.inRange(hsv, (0,0,97), (180,255,255))
    clutter = count(light, 39)-count(light, 21)
    return np.column_stack([count(mask, 21) for mask in (gold, red, blue)] + [clutter])


def banner_cover(image):
    """Share of the REMEMBER banner's purple across the top row of a rectified board."""
    hsv = cv2.cvtColor(image[S-20:S+20, S//2:-(S//2)], cv2.COLOR_BGR2HSV)
    return (cv2.inRange(hsv, (118,90,35), (140,175,95)) > 0).mean()


def read_rewards(samples, look="brass"):
    """Choose a clear view per cell and label only supported visual estimates."""
    evidence = np.stack([reward_evidence(img, look) for img in samples])
    gold, red, blue, clutter = evidence.transpose(2,0,1)
    # The REMEMBER banner covers only the top row, for about the first half of
    # the reveal, and dims or hides its rewards. Read that row from the frames
    # without the banner when at least four remain.
    use = np.ones(gold.shape, bool)
    clear = np.array([banner_cover(img) <= .08 for img in samples])
    if clear.sum() >= 4:
        use[:, :COLS] = clear[:, None]
    count = use.sum(0)
    def share(found):
        return (found & use).sum(0)/count
    # Count supporting frames. Blue covers disappear as the books turn
    # edge-on, while gold trim and hero effects only flash intermittently.
    support = np.column_stack([
        share((gold >= 22) & (blue < 6)),
        share((gold >= 3) & (gold < 21)),
        share((blue >= 4) & (blue < 80) & (gold < 22))*1.4,
        share(red >= 15)*2,
    ])
    # Cap each category using the installed arena configuration. Dummy
    # columns let the solver abstain instead of inventing missing rewards.
    kinds = np.repeat(np.arange(4), [12, 7, 4, 1])
    scores = np.column_stack((support[:,kinds], np.full((N,N), .12)))
    _, chosen = linear_sum_assignment(-scores)
    labels = np.full(N, '?', dtype='<U4')
    known = chosen < N
    labels[known] = np.array(['500','150','Tome','Life'])[kinds[chosen[known]]]
    pictures = []
    for k, (x,y) in enumerate(SLOTS.astype(int)):
        strength = {'500': gold[:,k], '150': gold[:,k]*3,
                    'Life': red[:,k], 'Tome': blue[:,k]}.get(labels[k], gold[:,k])
        score = np.where(use[:,k], np.minimum(strength, 42)-clutter[:,k]*.4, -np.inf)
        img = samples[score.argmax()]
        pictures.append(img[y-18:y+18,x-18:x+18].copy())
    return labels, pictures


class Tracker:
    def __init__(self, reveal):
        self.original = tiles(cv2.cvtColor(reveal, cv2.COLOR_BGR2GRAY))
        self.reveals = [(0., reveal.copy())]
        self.labels = self.pictures = None
        self.template = None
        self.lid_transform = None
        self.lid_candidate = None
        self.lid_since = None
        self.look = "brass"
        self.order = np.arange(N)
        self.uncertain = np.zeros(N, bool)
        self.waves = 0
        self.samples = []
        self.still_since = None
        self.last_home = None
        self.cover_since = None
        self.candidate = None
        self.quality = 0
        self.done = False
        self.warning = ""

    @property
    def locked(self):
        return self.lid_transform is not None or self.template is not None

    def locate_lids(self, image, time, force):
        for look in LIDS:
            centers = lid_grid(*lid_peaks(image, look))
            if centers is not None:
                break
        if centers is None:
            self.lid_candidate = None
            return False
        if (self.lid_candidate is None or look != self.look or
                np.max(abs(centers-self.lid_candidate)) > 4):
            self.lid_candidate = centers
            self.lid_since = time
            self.look = look
        if force or time-self.lid_since >= .1:
            self.lid_transform = cv2.findHomography(centers, GRID)[0]
            # Ignore the one-second spawn effect directly before lid lock.
            samples = [img for at, img in self.reveals if at < time-1.]
            if len(samples) >= 4:
                self.labels, self.pictures = read_rewards(samples, self.look)
            self.last_home = Reading(time, GRID.copy(), np.ones(N))
            self.samples.clear()
            self.still_since = None
        return True

    def learn(self, gray, time, force):
        batch = tiles(gray)
        median = np.median(batch, axis=0).astype(np.uint8)
        scores = similarity(batch, median)
        score = np.percentile(scores, 25)
        change = np.mean(cv2.absdiff(batch, self.original).astype(float), axis=(1, 2))
        # Spinning gold coins can also look alike. Require agreement across
        # more cells than the 19 coin rewards and a change at nearly every slot.
        if force or ((scores > .42).sum() >= 21 and score > .48 and np.median(change) > 13 and
                     np.percentile(change, 15) > 8 and median.std() > 10):
            if self.cover_since is None:
                self.cover_since = time
            if score >= self.quality or force:
                self.quality, self.candidate = score, median
            if force or time-self.cover_since >= .09:
                self.template = self.candidate
                self.last_home = Reading(time, GRID.copy(), np.ones(N))
        else:
            self.cover_since = None
            self.quality = 0

    def update(self, image, time, force=False):
        if self.done:
            return
        if self.lid_transform is None and not self.waves and time-self.reveals[-1][0] >= .09 and len(self.reveals)<75:
            self.reveals.append((time, image.copy()))
        if not self.waves and self.lid_transform is None and self.locate_lids(image, time, force):
            return
        if not self.locked or (force and not self.waves and self.lid_transform is None):
            if force:
                self.samples.clear()
                self.still_since = None
            self.learn(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), time, force)
            return
        if self.lid_transform is not None:
            raw, strengths = lid_peaks(image, self.look)
            points = project(raw, self.lid_transform) if len(raw) else raw
        else:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            points, strengths = peaks(gray, self.template)
        obs = Reading(time, points, strengths)
        distances = cdist(GRID, points)
        near = np.min(distances, axis=1, initial=10)
        home = np.count_nonzero(near < .12)
        if not self.samples:
            if home >= 21:
                self.last_home = obs
                if not self.waves and self.lid_transform is None:
                    self.learn(gray, time, False)
                return
            if self.lid_transform is None and not self.waves and home < 10 and time-self.last_home.time < .18:
                # The spawn animation may briefly cover every item in the
                # same effect. Reacquire if it vanishes before motion begins.
                off_grid = np.min(distances, axis=0, initial=10)
                if (off_grid < .45).sum() < 10:
                    self.template = None
                    self.quality = 0
                    self.cover_since = None
                    return
            if home > 18 or len(points) < 7:
                return
            self.samples = [self.last_home]
        self.samples.append(obs)
        if home >= 21:
            if self.still_since is None:
                self.still_since = time
            if time-self.still_since >= .083:
                if self.still_since-self.samples[1].time >= .09:
                    if self.lid_transform is not None:
                        move, risky = resolve_lids([o for o in self.samples[1:] if o.time < self.still_since])
                    else:
                        move, risky = resolve(self.samples)
                    if (move != np.arange(N)).sum() >= 2:
                        self.order = self.order[move]
                        self.uncertain = self.uncertain[move] | risky
                        self.waves += 1
                        self.done = self.waves >= WAVES
                self.samples.clear()
                self.last_home = obs
                self.still_since = None
        else:
            self.still_since = None
        if self.samples and time-self.samples[1].time > 7:
            self.finish("Lost the boxes")

    def box_centers(self):
        """Closed-box centers on the rectified board, in slot order."""
        if self.lid_transform is not None:
            return project(GRID, np.linalg.inv(self.lid_transform))
        return SLOTS.astype(np.float32)

    def finish(self, message="Stopped early"):
        if self.waves < WAVES:
            self.uncertain[:] = True
            self.warning = message
        self.done = True

