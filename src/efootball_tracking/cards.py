"""Card identity: which card version (player and edition) a lineup card is,
from its art, across matches.

The name is not an identity: a player has several cards with different
playing styles, and OCR cuts names short. The art (photo and background) is
fixed per card; rating, position, the left column (condition arrow or
nationality / club, alternating), the captain mark, the corner triangle and the
icon bar change, so they are left out.

1. `locate` finds the card's outline near where OCR put it (up to ~45 px off
   sideways when its name plate is half covered; the selected card is drawn up
   to ~8 % larger) and returns it aligned at 180x120.
2. `signature`: the card at half size, slightly blurred, in Lab.
3. `distance`: % of the art that differs (> DIFF) at the best shift of up to
   2 px, after a 3x3 erosion: misalignment only leaves thin lines at edges,
   which the erosion removes; a different face leaves a blob.
4. A card's reads (frames) are kept around their medoid (a read mid-animation
   or under a popup is off), and matched to the registry in the report
   database (`assign`): median distance to a known card's signatures below
   MATCH -> that card, else a new one.

Tuned on 7 matches (154 cards, 92 versions): same card <= 2.4, different
cards >= 10.7 (Messi, Neymar, Yamal, Kahn, Cubarsí in two versions; players on
the same background template). groundtruth/cards/ holds the reviewed labels.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np

W, H = 180, 120                         # card at 1080p, scale 1
# Offsets tried around the OCR position, px. A card placed by its name plate is
# off sideways when the plate is half covered (the text read is cut short).
SEARCH_X, SEARCH_Y = 64, 32
SCALES = [1.0 + 0.01 * i for i in range(9)]
EDGE = 60                               # Sobel step that counts as an edge
MIN_OUTLINE = 0.6                       # share of the outline on edges; below: covered (popup)
ART = (27, 10, 82, 46)                  # x0, y0, x1, y1 at half size: no left column, corner marks or icons
SHIFT = 2                               # px at half size
DIFF = 8                                # Lab step (OpenCV 8-bit units) that counts as different
MATCH = 4.0                             # % of the art: same card below
QUICK = 25.0                            # % of the art: a single pair above it is another card
KEEP = 4.0                              # % of the art: reads kept around the medoid
READS = 6                               # reads used per card
MAX_SIGNATURES = 4                      # stored per card (one per match)
SIG_SHAPE = (H // 2, W // 2, 3)


def _templates(s: float) -> tuple[np.ndarray, np.ndarray]:
    w, h = round(W * s), round(H * s)
    top_bottom = np.zeros((h, w), np.float32)
    top_bottom[0, :] = top_bottom[h - 1, :] = 1
    sides = np.zeros((h, w), np.float32)
    sides[:, 0] = sides[:, w - 1] = 1
    return top_bottom / top_bottom.sum(), sides / sides.sum()


_TEMPLATES = {s: _templates(s) for s in SCALES}


def locate(frame: np.ndarray, cx: float, cy: float) -> np.ndarray | None:
    """The card centred near (cx, cy), aligned and resized to WxH; None when its
    outline is not there (covered by a popup, off screen)."""
    mx, my = SEARCH_X + 8, SEARCH_Y + 8        # room for the largest scale
    x0, y0 = round(cx - W / 2) - mx, round(cy - H / 2) - my
    pad = 2 * W
    padded = cv2.copyMakeBorder(frame, pad, pad, pad, pad, cv2.BORDER_CONSTANT)
    wide = padded[y0 + pad:y0 + pad + H + 2 * my + 20, x0 + pad:x0 + pad + W + 2 * mx + 20]
    g = cv2.cvtColor(wide, cv2.COLOR_BGR2GRAY).astype(np.float32)
    ey = (np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1)) > EDGE).astype(np.float32)
    ex = (np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0)) > EDGE).astype(np.float32)
    ey = cv2.dilate(ey, np.ones((3, 1), np.uint8))
    ex = cv2.dilate(ex, np.ones((1, 3), np.uint8))
    best = (-1.0, 0, 0, 1.0)
    for s, (top_bottom, sides) in _TEMPLATES.items():
        r = 0.5 * cv2.matchTemplate(ey, top_bottom, cv2.TM_CCORR) + 0.5 * cv2.matchTemplate(ex, sides, cv2.TM_CCORR)
        # A larger card grows around its centre.
        nx, ny = mx - round((s - 1) * W / 2), my - round((s - 1) * H / 2)
        bx, by = max(nx - SEARCH_X, 0), max(ny - SEARCH_Y, 0)
        _, v, _, (x, y) = cv2.minMaxLoc(r[by:ny + SEARCH_Y + 1, bx:nx + SEARCH_X + 1])
        if v > best[0]:
            best = (v, x + bx, y + by, s)
    score, x, y, s = best
    if score < MIN_OUTLINE:
        return None
    card = wide[y:y + round(H * s), x:x + round(W * s)]
    return cv2.resize(card, (W, H), interpolation=cv2.INTER_AREA) if s != 1.0 else card.copy()


def signature(card: np.ndarray) -> np.ndarray:
    """Half-size, blurred, 8-bit Lab image of an aligned card (SIG_SHAPE)."""
    small = cv2.resize(card, (W // 2, H // 2), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(cv2.GaussianBlur(small, (0, 0), 1.0), cv2.COLOR_BGR2LAB)


def distance(a: np.ndarray, b: np.ndarray) -> float:
    """% of a's art that differs from b's, at the best shift of b."""
    x0, y0, x1, y1 = ART
    art = a[y0:y1, x0:x1].astype(np.float32)
    shifts = np.stack([b[y0 + dy:y1 + dy, x0 + dx:x1 + dx]
                       for dy in range(-SHIFT, SHIFT + 1) for dx in range(-SHIFT, SHIFT + 1)]).astype(np.float32)
    diff = np.abs(shifts - art).mean(axis=3)
    best = cv2.erode(diff[np.argmin(diff.mean(axis=(1, 2)))], np.ones((3, 3), np.uint8))
    return float((best > DIFF).mean() * 100)


def _median(sigs: list[np.ndarray], others: list[np.ndarray]) -> float:
    return float(np.median([distance(a, b) for a in sigs for b in others]))


@dataclass
class Seen:
    """One lineup card's art: the reads kept (medoid first) and its aligned crop."""
    team: str
    idx: int                            # 1-based, as lineup_players.idx
    name: str
    signatures: list[np.ndarray] = field(default_factory=list)
    crop: np.ndarray | None = None


def _spread(reads: list, n: int) -> list:
    if len(reads) <= n:
        return list(reads)
    return [reads[round(i * (len(reads) - 1) / (n - 1))] for i in range(n)]


def read(frame: Callable[[float], np.ndarray], teams) -> dict[tuple[str, int], Seen]:
    """The art of every card of `teams` (lineup.TeamLineup by team), from up
    to READS of its reads; cards whose outline is never found are left out."""
    out = {}
    for team in teams.values():
        for i, c in enumerate(team.cards):
            crops = [crop for t, x, y in _spread(c.reads or [(c.t, c.x, c.y)], READS)
                     if (crop := locate(frame(t), x, y)) is not None]
            if not crops:
                continue
            sigs = [signature(k) for k in crops]
            d = np.array([[distance(a, b) for b in sigs] for a in sigs])
            med = int(np.argmin(np.median(d, axis=1)))
            keep = [med] + [j for j in np.argsort(d[med]) if j != med and d[med, j] <= KEEP]
            out[(team.team, i + 1)] = Seen(team.team, i + 1, c.name, [sigs[j] for j in keep], crops[med])
    return out


def _registry(con: sqlite3.Connection) -> dict[int, list[np.ndarray]]:
    known: dict[int, list[np.ndarray]] = {}
    for card_id, blob in con.execute("SELECT card_id, signature FROM card_signatures ORDER BY card_id, match_id"):
        known.setdefault(card_id, []).append(np.frombuffer(blob, np.uint8).reshape(SIG_SHAPE))
    return known


def assign(con: sqlite3.Connection, match_id: str, seen: dict[tuple[str, int], Seen],
           images: dict[tuple[str, int], str]) -> dict[tuple[str, int], tuple[int, float | None]]:
    """Card id (and distance to it, None when new) of every seen card, adding
    new cards and up to MAX_SIGNATURES signatures (one per match) per card.
    Runs inside the caller's write transaction. A match processed again finds
    its own signatures, so ids are stable."""
    known = _registry(con)
    out = {}
    for key, s in sorted(seen.items()):
        # One medoid-to-signature distance first: other cards are mostly far above QUICK.
        near = [cid for cid, sigs in known.items() if distance(s.signatures[0], sigs[0]) < QUICK]
        best, best_id = min(((_median(s.signatures, known[cid][:MAX_SIGNATURES]), cid) for cid in near),
                            default=(None, None))
        if best is not None and best < MATCH:
            card_id = best_id
            out[key] = (card_id, round(best, 2))
        else:
            card_id = con.execute("INSERT INTO cards (name, image) VALUES (?, ?) RETURNING id",
                                  (s.name, images.get(key))).fetchone()[0]
            known[card_id] = []
            out[key] = (card_id, None)
        have = con.execute("SELECT count(*), max(match_id = ?) FROM card_signatures WHERE card_id = ?",
                           (match_id, card_id)).fetchone()
        if have[0] < MAX_SIGNATURES and not have[1]:
            con.execute("INSERT INTO card_signatures VALUES (?, ?, ?)", (card_id, match_id, s.signatures[0].tobytes()))
            known[card_id].append(s.signatures[0])
    return out


def check(con: sqlite3.Connection, truth: dict[str, dict]) -> tuple[list[str], list[str], int]:
    """Stored card ids against reviewed labels (groundtruth/cards/<id>.json by
    match id): merges (one id for several labels), splits (one label under
    several ids), and how many labelled cards were found stored."""
    ids: dict[int, set[str]] = {}
    labels: dict[str, set[int]] = {}
    found = 0
    for mid, doc in truth.items():
        for team, cs in doc["teams"].items():
            for c in cs:
                row = con.execute("""SELECT l.card_id, p.name FROM lineup_cards l JOIN lineup_players p
                                     USING (match_id, team, idx) WHERE match_id = ? AND team = ? AND idx = ?""",
                                  (mid, team, c["idx"])).fetchone()
                if row is None:
                    continue
                found += 1
                ids.setdefault(row[0], set()).add(c["card"])
                labels.setdefault(c["card"], set()).add(row[0])
    merges = [f"card {i}: {sorted(ls)}" for i, ls in sorted(ids.items()) if len(ls) > 1]
    splits = [f"{label}: cards {sorted(cs)}" for label, cs in sorted(labels.items()) if len(cs) > 1]
    return merges, splits, found
