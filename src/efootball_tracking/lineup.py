"""Lineup screens, the starting-XI list and the individual-instructions panel,
read by OCR from the pre-match (and half-time) menus of a recording.

- Lineup screen ("Força coletiva" on the right): coach photo, the 11 cards
  (rating, position, face, name) laid out on a pitch, the formation (bottom
  left) and the team playing style (bottom right). The user's own team has the
  "Pronto" button (radar team "a"), the opponent's "Fechar" (team "b"). Both
  can toggle attack / defence layouts ("Ataque" / "Defesa" label). The team's
  name shows in a side panel: the own one on the right (under "Força coletiva",
  when "Time" is selected), the opponent's on the left (under its badge).
- "Titulares": shirt number and name of each starter.
- "Instruções individuais": the slots Ataque1/2 and Defesa1/2 with the
  instruction of each; an instruction's detail page shows the chosen player
  under its mini pitch.

Keyframes are prefiltered cheaply (the yellow team-strength number, the white
"Titulares" bar) and only those are read; their OCR boxes are cached in
data/lineups/<id>.json, so parsing can change without reading again.
"""

import difflib
import json
import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import gamestats as gs
from .gamestats import Box, _norm
from .video import keyframe_times

POSITIONS = {"GO", "ZC", "LE", "LD", "VOL", "MLG", "MLE", "MLD", "MAT", "PTE", "PTD", "SA", "CA"}
PITCH = (395, 45, 1530, 945)            # lineup pitch frame, 1080p
CARD = (-18, -40, 162, 80)              # card rectangle relative to the position label's top-left
COACH_PHOTO = (116, 169, 292, 345)
COACH_NAME = (90, 350, 320, 410)        # opponent's coach under the photo (own screen: "Táticas"), centres
# Where the team's name shows (centres): own screen right panel, opponent's left one
# (first line: long names wrap). Other texts land there too; meta matches them by name.
NAME_PANEL = {"a": (1540, 440, 1900, 515), "b": (60, 640, 360, 700)}
DETAIL = (395, 900)                     # x range of an instruction's detail page
SLOT_RE = re.compile(r"(ataque|defesa)\s*([12])")
SLOTS = {"ataque": "attack", "defesa": "defence"}
FORMATION_RE = re.compile(r"\d(-\d){2,4}")
NAME_MATCH = 0.6                        # difflib ratio to take a Titulares name for a card
NAME_DY = 62                            # card centre above the top of its name plate, px
MIN_LABELS = 8                          # position labels that make a lineup without a formation read
RATING = (40, 130)

SCAN = (384, 216)                       # prefilter scale (0.2)
CACHE_DIR = Path("data/lineups")


@dataclass
class Card:
    position: str
    name: str
    rating: int | None
    x: float                            # card centre on the screen, px
    y: float
    t: float                            # frame the card is cropped from
    number: int | None = None
    image: str = ""                     # path under the media dir, once saved
    role: int | None = None             # report role matched to the card (match_roles)
    reads: list[tuple[float, float, float]] = field(default_factory=list)  # (t, x, y) of every read of it
    card_id: int | None = None          # card identity (cards.assign)
    card_distance: float | None = None  # to the known card it matched; None for a new card


@dataclass
class Screen:
    team: str                           # "a" (own, "Pronto") or "b" (opponent, "Fechar")
    t: float
    tab: str                            # "attack", "defence" or "" (no label)
    formation: str | None
    style: str | None
    coach: str | None
    cards: list[Card]
    panel: list[str] = field(default_factory=list)      # texts where the team's name shows (NAME_PANEL)


@dataclass
class TeamLineup:
    team: str
    style: str | None = None
    coach: str | None = None
    panel: list[str] = field(default_factory=list)      # distinct NAME_PANEL texts over the screens
    formations: dict[str, str] = field(default_factory=dict)    # tab -> formation
    tab: str = ""                       # layout of `cards`
    cards: list[Card] = field(default_factory=list)
    photo_t: float | None = None        # frame with an unobstructed coach photo
    coach_image: str = ""


@dataclass
class Slot:
    slot: str                           # attack1, attack2, defence1, defence2
    instruction: str                    # as shown ("Defensivo", "Marcação pressão", "Desligado")
    player: str | None = None           # chosen player, when its detail page was seen


@dataclass
class Change:
    t: float                            # seconds of the recording
    team: str
    what: str                           # style, formation[_attack|_defence], a slot, target:<instruction>
    value: str


@dataclass
class Detected:
    teams: dict[str, TeamLineup]
    slots: list[Slot]
    starters: list[list[tuple[int | None, str]]]    # each Titulares list read
    changes: list[Change] = field(default_factory=list)


def _inside(b: Box, rect: tuple[float, float, float, float]) -> bool:
    return rect[0] <= b.cx <= rect[2] and rect[1] <= b.cy <= rect[3]


def _int(s: str) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,3})\D?\s*", s)
    return int(m[1]) if m else None


def _has(boxes: list[Box], text: str) -> bool:
    return any(text in _norm(b.text) for b in boxes)


def parse_screen(boxes: list[Box], t: float = 0.0) -> Screen | None:
    """A lineup screen with the full pitch in view, None otherwise."""
    if not _has(boxes, "forca coletiva"):
        return None
    button = next((_norm(b.text) for b in boxes if b.x0 > 1600 and b.y1 < 130
                   and _norm(b.text) in ("pronto", "fechar")), None)
    if button is None:
        return None
    team = "a" if button == "pronto" else "b"
    pitch = [b for b in boxes if _inside(b, PITCH)]
    labels = [b for b in pitch if b.text.strip().upper() in POSITIONS]
    formation = next((b.text.strip() for b in pitch if b.cy > 850 and b.x1 < 700
                      and FORMATION_RE.fullmatch(b.text.strip())), None)
    if formation is None and len(labels) < MIN_LABELS:
        return None                     # the pitch is shifted (instructions detail) or covered
    style = next((b.text.strip() for b in pitch if b.cy > 850 and b.x1 > 1300
                  and not FORMATION_RE.fullmatch(b.text.strip())), None)
    tab = next((SLOTS[_norm(b.text)] for b in boxes if 1350 < b.x0 < 1530 and b.y1 < 120
                and _norm(b.text) in SLOTS), "")     # the same words name the layout
    coach = None
    if team == "b":
        coach = next((b.text.strip() for b in boxes if _inside(b, COACH_NAME)), None)
        if coach is not None and _norm(coach) == "taticas":
            coach = None
        if tab and coach is None:
            return None                 # "Fechar" over the own screen's layout: a transition frame
    panel = [b.text.strip() for b in boxes if _inside(b, NAME_PANEL[team]) and b.text.strip()]

    used = {id(b) for b in labels}
    cards = []
    for p in labels:
        cx = p.x0 + (CARD[0] + CARD[2]) / 2
        names = [b for b in pitch if id(b) not in used and _int(b.text) is None
                 and p.y1 + 40 < b.y0 < p.y1 + 80 and abs(b.cx - cx) < 95]
        ratings = [v for b in pitch if (v := _int(b.text)) is not None and RATING[0] <= v <= RATING[1]
                   and 0 < p.y0 - b.cy < 40 and abs(b.x0 - (p.x0 - 12)) < 25]
        name = min(names, key=lambda b: abs(b.cx - cx)) if names else None
        cy = p.y0 + (CARD[1] + CARD[3]) / 2
        if name is not None:
            used.add(id(name))
            if abs(name.cx - cx) < 25:          # the plate is centred under the card: more exact
                cx, cy = name.cx, name.y0 - NAME_DY
        cards.append(Card(p.text.strip().upper(), name.text.strip() if name else "",
                          ratings[0] if ratings else None, cx, cy, t))
    # A card whose position label was not read still has its name plate. Club badges
    # read as short capitals ("SPFC") are not names.
    for b in pitch:
        text = b.text.strip()
        badge = text.isupper() and " " not in text and len(text) <= 5
        if (id(b) not in used and 100 < b.y0 and b.cy < 850 and _int(text) is None and not badge
                and sum(ch.isalpha() for ch in text) >= 4 and text.upper() not in POSITIONS):
            cards.append(Card("", b.text.strip(), None, b.cx, b.y0 - NAME_DY, t))
    return Screen(team, t, tab, formation, style, coach, cards, panel)


def parse_starters(boxes: list[Box]) -> list[tuple[int | None, str]]:
    """The "Titulares" list: (number, name) per row, [] if not on screen."""
    head = next((b for b in boxes if _norm(b.text) == "titulares"), None)
    if head is None:
        return []
    names = sorted((b for b in boxes if abs(b.x0 - head.x0) < 20 and head.y1 < b.y0 < head.y1 + 520),
                   key=lambda b: b.cy)
    rows = []
    for n in names:
        num = [v for b in boxes if b.x1 < head.x0 and abs(b.cy - n.cy) < 15
               and (v := _int(b.text)) is not None]
        rows.append((num[0] if num else None, n.text.strip()))
    return rows


def parse_slots(boxes: list[Box]) -> dict[str, str]:
    """slot -> instruction on the individual-instructions panel."""
    out = {}
    for b in boxes:
        m = SLOT_RE.fullmatch(_norm(b.text))
        if m and b.x1 < 380:
            below = [v for v in boxes if abs(v.x0 - b.x0) < 15 and 20 < v.cy - b.cy < 60]
            if below:
                out[f"{SLOTS[m[1]]}{m[2]}"] = below[0].text.strip()
    return out


def parse_detail(boxes: list[Box]) -> tuple[str, str] | None:
    """(instruction, chosen player) on an instruction's detail page."""
    if not _has(boxes, "instrucoes individuais") and not _has(boxes, "instrucoesindividuais"):
        return None
    title = next((b for b in boxes if DETAIL[0] < b.x0 < DETAIL[1] and 165 < b.cy < 235), None)
    player = next((b for b in boxes if DETAIL[0] < b.x0 < DETAIL[1] and 870 < b.cy < 940), None)
    # The detail page has the instruction's description under its title.
    described = any(DETAIL[0] < b.x0 < DETAIL[0] + 40 and 230 < b.cy < 280 and len(b.text) > 25 for b in boxes)
    if title is None or player is None or not described:
        return None
    return title.text.strip(), player.text.strip()


def _vote(names: list[str]) -> str:
    """Most frequent read; ties go to the longest (occluded reads are cut short)."""
    full = [n for n in names if n and not n.endswith(("...", "…"))] or [n for n in names if n]
    if not full:
        return ""
    c = Counter(full)
    return max(c, key=lambda n: (c[n], len(n)))


def _last(values: list[str | None]) -> str | None:
    """The latest read: settings are often changed just before leaving the screen."""
    return next((v for v in reversed(values) if v), None)


def _merge(screens: list[Screen]) -> TeamLineup:
    team = TeamLineup(screens[0].team)
    team.style = _last([s.style for s in screens])
    team.coach = _vote([s.coach or "" for s in screens]) or None
    team.panel = sorted({p for s in screens for p in s.panel})
    for tab in {s.tab for s in screens}:
        if f := _last([s.formation for s in screens if s.tab == tab]):
            team.formations[tab] = f
    # Cards of one layout: the most read one; on a tie defence, as it matches the radar's
    # out-of-possession shape.
    reads = Counter(s.tab for s in screens)
    team.tab = max(("defence", "", "attack"), key=lambda t: (reads[t], -("defence", "", "attack").index(t)))
    groups: list[list[Card]] = []
    named = {}                          # frame -> cards read with a name (fewer: something covers it)
    for s in (s for s in screens if s.tab == team.tab):
        named[s.t] = sum(bool(c.name) for c in s.cards)
        for c in s.cards:
            g = next((g for g in groups if abs(g[0].x - c.x) < 30 and abs(g[0].y - c.y) < 30), None)
            if g is None:
                groups.append([c])
            else:
                g.append(c)
    # One card per name (a label-less read can land a little off its card), then the
    # groups backed by position labels: stray texts (popups, badges) have none.
    by_name: dict[str, list[Card]] = {}
    for g in groups:
        by_name.setdefault(_vote([c.name for c in g]) or f"#{id(g)}", []).extend(g)
    ranked = sorted(by_name.values(), key=lambda g: (sum(bool(c.position) for c in g), len(g)), reverse=True)
    for g in ranked[:11]:
        name = _vote([c.name for c in g])
        src = max((c for c in g if c.name == name), key=lambda c: (bool(c.position), named[c.t], c.t),
                  default=g[0])
        # A spot can show another card in other frames (a swap): only the reads with its name.
        reads = sorted({(c.t, c.x, c.y) for c in g if c.name == name}) or [(src.t, src.x, src.y)]
        team.cards.append(Card(_vote([c.position for c in g]), name,
                               Counter(c.rating for c in g if c.rating).most_common(1)[0][0]
                               if any(c.rating for c in g) else None, src.x, src.y, src.t,
                               reads=reads))
    team.cards.sort(key=lambda c: (-c.y, c.x))      # goalkeeper first, then up the pitch
    return team


def _number_cards(team: TeamLineup, lists: list[list[tuple[int | None, str]]]) -> None:
    """Shirt numbers (and clean names) from the Titulares list that fits the team best."""
    def score(rows):
        names = [n for _, n in rows]
        return sum(bool(difflib.get_close_matches(c.name, names, 1, NAME_MATCH)) for c in team.cards)
    best = max(lists, key=score, default=None)
    if not best or score(best) < 6:
        return
    unmatched = []
    for c in team.cards:
        m = difflib.get_close_matches(c.name, [n for _, n in best], 1, NAME_MATCH)
        if m:
            c.name = m[0]
            c.number = next(num for num, n in best if n == m[0])
        else:
            unmatched.append(c)
    # One card left without a readable name and one name left on the list: they go together.
    left = [(num, n) for num, n in best if n not in {c.name for c in team.cards}]
    if len(unmatched) == 1 and len(left) == 1:
        unmatched[0].number, unmatched[0].name = left[0]


def _assign(slots: dict[str, str], details: list[tuple[str, str]]) -> list[Slot]:
    """Players seen on detail pages go, in order, to the slots with that instruction."""
    seen: dict[str, list[str]] = defaultdict(list)
    for instr, player in details:
        if player not in seen[_norm(instr)]:
            seen[_norm(instr)].append(player)
    out = []
    for slot in sorted(slots):
        instr = slots[slot]
        queue = seen.get(_norm(instr), [])
        out.append(Slot(slot, instr, queue.pop(0) if queue else None))
    return out


def _changes(team: str, start: dict[str, str | None], reads: list[tuple[float, str, str]]) -> list[Change]:
    """Settings that differ from the kickoff ones, in time order (one entry per new value)."""
    current = dict(start)
    out = []
    for t, what, value in reads:
        if value and _norm(value) != _norm(current.get(what) or ""):
            out.append(Change(t, team, what, value))
            current[what] = value
    return out


def detect(frames: list[tuple[float, list[Box]]], kickoff: float | None = None) -> Detected:
    """What the screens show at kickoff (the last menus before `kickoff`, the
    first radar frame; everything when None or when nothing comes before it),
    and the settings changed later (half-time, pauses)."""
    frames = sorted(frames, key=lambda f: f[0])
    pre = [f for f in frames if kickoff is None or f[0] < kickoff] or frames
    later = [f for f in frames if kickoff is not None and f[0] >= kickoff and pre is not frames]
    screens = [s for t, b in pre if (s := parse_screen(b, t)) is not None]
    teams = {}
    for team in ("a", "b"):
        mine = [s for s in screens if s.team == team]
        if mine:
            teams[team] = _merge(mine)
    starters = [rows for _, b in frames if len(rows := parse_starters(b)) >= 11]
    for t in teams.values():
        _number_cards(t, starters)
    # Coach photo: a lineup frame whose left panel is the plain one ("Táticas" / the coach's name).
    for t, b in frames:
        s = parse_screen(b, t)
        if s and s.team in teams and teams[s.team].photo_t is None and (
                _has(b, "taticas") or s.coach):
            teams[s.team].photo_t = t
    slots: dict[str, str] = {}
    details = []
    for _, b in pre:
        slots.update(parse_slots(b))      # the last read of each slot wins
        if (d := parse_detail(b)) is not None:
            details.append(d)
    assigned = _assign(slots, details)

    changes: list[Change] = []
    for team, tl in teams.items():
        reads = []
        for t, b in later:
            s = parse_screen(b, t)
            if s is not None and s.team == team:
                reads.append((t, "style", s.style or ""))
                reads.append((t, f"formation_{s.tab}" if s.tab else "formation", s.formation or ""))
        start = {"style": tl.style, **{(f"formation_{k}" if k else "formation"): v
                                       for k, v in tl.formations.items()}}
        changes += _changes(team, start, reads)
    slot_reads = [(t, slot, instr) for t, b in later for slot, instr in parse_slots(b).items()]
    slot_reads += [(t, f"target:{_norm(d[0])}", d[1]) for t, b in later if (d := parse_detail(b))]
    start = {s.slot: s.instruction for s in assigned}
    start |= {f"target:{_norm(s.instruction)}": s.player for s in assigned if s.player}
    changes += [c for c in _changes("a", start, slot_reads)
                if not (c.what.startswith("target:") and c.value in {s.player for s in assigned})]
    return Detected(teams, assigned, starters, sorted(changes, key=lambda c: c.t))


# --- reading the recording -------------------------------------------------

def candidates(video: str) -> list[float]:
    """Keyframes that may show a lineup / Titulares / instructions screen."""
    w, h = SCAN
    times = keyframe_times(video)
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-skip_frame", "nokey", "-i", video,
                             "-vf", f"scale={w}:{h}", "-fps_mode", "passthrough", "-f", "rawvideo",
                             "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    assert proc.stdout is not None
    out = []
    try:
        for t in times:
            buf = proc.stdout.read(w * h * 3)
            if len(buf) < w * h * 3:
                break
            hsv = cv2.cvtColor(np.frombuffer(buf, np.uint8).reshape(h, w, 3), cv2.COLOR_BGR2HSV)
            force = (cv2.inRange(hsv[51:66, 325:361], *map(np.array, gs.YELLOW_HSV)) > 0).mean()
            bar = hsv[36:42, 34:108]
            white = ((bar[..., 2] > 200) & (bar[..., 1] < 40)).mean()
            if force >= 0.12 or white >= 0.5:
                out.append(t)
    finally:
        proc.stdout.close()
        proc.wait()
    return out


def read(video: str, refresh: bool = False) -> list[tuple[float, list[Box]]]:
    """OCR boxes of the candidate keyframes, cached in data/lineups/<id>.json."""
    path = CACHE_DIR / f"{Path(video).stem}.json"
    if path.exists() and not refresh:
        return [(f["t"], [Box(*b) for b in f["boxes"]]) for f in json.loads(path.read_text())]
    reader = gs.Reader()
    frames = [(t, reader.boxes(gs._frame(video, t))) for t in candidates(video)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([{"t": t, "boxes": [[round(b.x0), round(b.y0), round(b.x1), round(b.y1), b.text]
                                                   for b in bx]} for t, bx in frames], ensure_ascii=False))
    return frames


class Frames:
    """Frames of one recording by time, decoded once."""

    def __init__(self, video: str) -> None:
        self.video = video
        self.cache: dict[float, np.ndarray] = {}

    def __call__(self, t: float) -> np.ndarray:
        if t not in self.cache:
            self.cache[t] = gs._frame(self.video, t)
        return self.cache[t]


def save_images(frame: Frames, det: Detected, media: Path, match_id: str,
                aligned: dict[tuple[str, int], np.ndarray] | None = None) -> None:
    """Card and coach crops as PNG under media/<match_id>/; sets Card.image / coach_image.
    A card's crop is its aligned one (cards.read, by (team, 1-based idx)) when found."""
    out = media / match_id
    out.mkdir(parents=True, exist_ok=True)
    aligned = aligned or {}
    for team in det.teams.values():
        for i, c in enumerate(team.cards):
            crop = aligned.get((team.team, i + 1))
            if crop is None:
                x0, y0 = int(c.x - (CARD[2] - CARD[0]) / 2), int(c.y - (CARD[3] - CARD[1]) / 2)
                crop = frame(c.t)[max(y0, 0):y0 + CARD[3] - CARD[1], max(x0, 0):x0 + CARD[2] - CARD[0]]
            name = f"card-{team.team}-{i + 1:02d}.png"
            cv2.imwrite(str(out / name), crop)
            c.image = f"{match_id}/{name}"
        if team.photo_t is not None:
            x0, y0, x1, y1 = COACH_PHOTO
            cv2.imwrite(str(out / f"coach-{team.team}.png"), frame(team.photo_t)[y0:y1, x0:x1])
            team.coach_image = f"{match_id}/coach-{team.team}.png"


def pitch_xy(c: Card) -> tuple[float, float]:
    """Card centre on the lineup pitch: x 0..1 left to right, y 0 own goal line .. 1 opponent's."""
    x0, y0, x1, y1 = PITCH
    return (c.x - x0) / (x1 - x0), (y1 - c.y) / (y1 - y0)


LAYOUT_PHASE = {"defence": "out", "attack": "in", "": "all"}


def match_roles(cards: list[Card], roles: dict[int, tuple[float, float]]) -> dict[int, int]:
    """Card index -> report role (1 = goalkeeper), by shape.

    `roles` are the team's mean role positions (normalized: attacking toward
    x = 105, y = 0 on the team's left). The lineup screen draws the team
    attacking up, so its left touchline is the team's left. Both shapes are
    centred and scaled per axis, then matched by least squares; the "GO" card
    (or the deepest) is the goalkeeper.
    """
    from scipy.optimize import linear_sum_assignment

    if len(cards) < 8 or 1 not in roles:
        return {}
    gk = next((i for i, c in enumerate(cards) if c.position == "GO"),
              min(range(len(cards)), key=lambda i: pitch_xy(cards[i])[1]))
    ci = [i for i in range(len(cards)) if i != gk]
    ri = [r for r in sorted(roles) if r != 1]
    a = np.array([[pitch_xy(cards[i])[1] * 105, pitch_xy(cards[i])[0] * 68] for i in ci])
    b = np.array([roles[r] for r in ri])

    def std(m):
        return (m - m.mean(axis=0)) / np.where(m.std(axis=0) > 0, m.std(axis=0), 1)

    cost = ((std(a)[:, None, :] - std(b)[None, :, :]) ** 2).sum(axis=2)
    rows, cols = linear_sum_assignment(cost)
    return {gk: 1, **{ci[r]: ri[c] for r, c in zip(rows, cols, strict=True)}}


def to_json(det: Detected) -> str:
    return json.dumps(asdict(det), ensure_ascii=False, indent=1)


def from_json(text: str) -> Detected:
    d = json.loads(text)
    teams = {k: TeamLineup(**{**t, "cards": [Card(**c) for c in t["cards"]]}) for k, t in d["teams"].items()}
    return Detected(teams, [Slot(**s) for s in d["slots"]],
                    [[tuple(r) for r in rows] for rows in d["starters"]],
                    [Change(**c) for c in d.get("changes", [])])
