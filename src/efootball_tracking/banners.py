"""In-play banners: the yellow panel beside the HUD clock that names who goes off
and who comes on in a substitution, and who got a yellow or red card or is being
treated, read by OCR.

Contract (match_cli.py and store.py use these; do not change them):

- `detect(video, rec, det, refresh=False)` -> Found, in time order. `rec`: the
  recording's teams (sides, codes); `det`: the lineup screens (cards with names
  and report roles), None when not read.
- Substitution.role: the report role of player_out (from the lineup cards, or
  an earlier substitution's player_in), which player_in takes over.

The banner is read frame by frame in banners_video.py (cached in
data/banners/<id>.json); `parse` turns the reads into events. A change shows
the name going off (red arrow), then the one coming on (green arrow), about a
second each, at the first stoppage after it was made (half-time changes at the
second-half restart); several changes run one after the other. A name must be
read on MIN_READS frames; a name going off that no name coming on follows (the
whistle can cut the panel short) gives no substitution.

Team, by three rules that feed each other until nothing changes:
- names: the player going off (or booked) must be on that team's pitch (its
  lineup cards, changed by the substitutions settled so far), the one coming
  on must not be;
- crest: nearer to the mean crest of one team's banners (those whose player is
  on one starting lineup only), unless both sides are the same club;
- blocks: at one stoppage one team's changes are shown together, then the
  other's (either team first), so an unknown change inside a team's block is
  that team's.
What none of them settles stays None (same names on both sides, one change
alone at its stoppage).

The roles come from the lineup cards' `role`, which match_cli sets after the
report is built: `assign_roles` sets them again once it has.
"""

from dataclasses import dataclass, field
from difflib import SequenceMatcher

import numpy as np

from . import hud
from .banners_video import Frame, kind_of, norm, read
from .lineup import Detected
from .recordings import Recording

KINDS = ("yellow", "red", "injury", "injury_back")


@dataclass
class Substitution:
    t: float                    # recording time of the banner
    game_s: float | None        # HUD clock then
    team: str | None            # radar team; None when it could not be told
    player_out: str
    player_in: str
    role: int | None = None


@dataclass
class Incident:
    t: float
    game_s: float | None
    kind: str                   # one of KINDS
    team: str | None
    player: str


@dataclass
class Found:
    substitutions: list[Substitution] = field(default_factory=list)
    incidents: list[Incident] = field(default_factory=list)


MIN_NAME_SCORE = 0.8
MIN_NAME_LETTERS = 3
SAME_NAME_RATIO = 0.8
MIN_CARD_RUN = 7         # letters in common with a lineup card's name cut by its OCR
MIN_READS = 2            # a name read on one frame only is the panel changing (its mark misread)
SHOW_GAP_S = 4.0         # reads of one name on the banner (it may blink out once)
PAIR_GAP_S = 6.0         # the name coming on follows the one going off within this
INCIDENT_GAP_S = 6.0
BURST_GAP_S = 10.0       # changes shown at one stoppage follow each other this close
# Crest thumbnails (mean abs difference, 0-255): one team's banners differ by
# a few units, two clubs' crests by tens.
CREST_MIN_GAP = 15.0
CREST_MARGIN = 0.6       # the nearer team's crest must be this much nearer than the other's


def same_name(a: str, b: str) -> bool:
    """Two reads of one name: equal, one cut short or glued (no space), or close."""
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    ca, cb = a.replace(" ", ""), b.replace(" ", "")
    if ca == cb:
        return True
    short, long_ = sorted((ca, cb), key=len)
    if len(short) >= 5 and long_.startswith(short):
        return True
    return SequenceMatcher(None, ca, cb).ratio() >= SAME_NAME_RATIO


def on_card(card: str, name: str) -> bool:
    """A banner name against a lineup card's, which the lineup OCR may have cut
    at either end ("Carles Pr", "ank Lampard"): the same name, or a long enough
    common run of letters."""
    if same_name(card, name):
        return True
    a, b = norm(card).replace(" ", ""), norm(name).replace(" ", "")
    if not a or not b:
        return False
    run = SequenceMatcher(None, a, b).find_longest_match(0, len(a), 0, len(b)).size
    return run >= MIN_CARD_RUN and run >= 0.6 * min(len(a), len(b))


@dataclass
class Showing:
    """One name on the banner: consecutive reads of the same kind, mark and name."""
    t: float
    end: float
    kind: str
    mark: str | None
    names: list[tuple[str, float]]
    crests: list[list[int]]

    @property
    def name(self) -> str:
        """The read seen most often, the best scored among those."""
        counts: dict[str, int] = {}
        for n, _ in self.names:
            counts[n] = counts.get(n, 0) + 1
        return max(self.names, key=lambda n: (counts[n[0]], n[1]))[0]

    @property
    def crest(self) -> np.ndarray:
        return np.mean(np.array(self.crests, float), axis=0)


def showings(frames: list[Frame]) -> list[Showing]:
    out: list[Showing] = []
    for f in sorted(frames, key=lambda f: f.t):
        kind = kind_of(f.title)
        if kind is None or f.name_score < MIN_NAME_SCORE or sum(c.isalpha() for c in f.name) < MIN_NAME_LETTERS:
            continue
        m = f.mark if kind == "sub" else None
        if kind == "sub" and m is None:
            continue
        last = out[-1] if out else None
        if last and last.kind == kind and last.mark == m and f.t - last.end <= SHOW_GAP_S \
                and same_name(last.name, f.name):
            last.end = f.t
            last.names.append((f.name, f.name_score))
            last.crests.append(f.crest)
        else:
            out.append(Showing(f.t, f.t, kind, m, [(f.name, f.name_score)], [f.crest]))
    return out


@dataclass
class _Event:
    show: Showing
    player: str
    player_in: str | None = None      # substitutions only
    team: str | None = None


def events(shows: list[Showing]) -> list[_Event]:
    """Incidents (one per showing, repeats merged) and substitutions (a name
    going off followed by another coming on). An unpaired name is dropped."""
    out: list[_Event] = []
    pending: Showing | None = None
    for s in shows:
        if len(s.names) < MIN_READS:
            continue
        if s.kind == "sub":
            if s.mark == "off":
                pending = s
            elif pending is not None and s.t - pending.end <= PAIR_GAP_S and not same_name(pending.name, s.name):
                out.append(_Event(pending, pending.name, s.name))
                pending = None
            continue
        prev = next((e for e in reversed(out) if e.player_in is None and e.show.kind == s.kind), None)
        if prev and s.t - prev.show.end <= INCIDENT_GAP_S and same_name(prev.player, s.name):
            prev.show.end = s.end
            continue
        out.append(_Event(s, s.name))
    return out


def _has(names: set[str], name: str) -> str | None:
    return next((n for n in names if on_card(n, name)), None)


def _by_names(evs: list[_Event], start: dict[str, set[str]], teams: list[str | None]) -> list[str | None]:
    """Teams from the names, walking the events in order. Teams already known
    stay and move their players."""
    pitch = {k: set(v) for k, v in start.items()}
    out: list[str | None] = []
    for e, known in zip(evs, teams, strict=True):
        team = known
        if team is None:
            cands = [k for k in ("a", "b") if _has(pitch[k], e.player)
                     and (e.player_in is None or not _has(pitch[k], e.player_in))]
            team = cands[0] if len(cands) == 1 else None
        if team is not None and e.player_in is not None:
            pitch[team].discard(_has(pitch[team], e.player) or "")
            pitch[team].add(e.player_in)
        out.append(team)
    return out


def _bursts(evs: list[_Event]) -> list[list[int]]:
    """Indices of the substitutions shown one after the other at one stoppage."""
    out: list[list[int]] = []
    for i, e in enumerate(evs):
        if e.player_in is None:
            continue
        if out and e.show.t - evs[out[-1][-1]].show.end <= BURST_GAP_S:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _by_blocks(evs: list[_Event], teams: list[str | None]) -> list[str | None]:
    """An unknown change between two of one team at one stoppage is that
    team's; once both teams show up there, one before the first team's last
    is the first team's and one after the second team's first is the second's."""
    out = list(teams)
    for burst in _bursts(evs):
        known = [(pos, teams[i]) for pos, i in enumerate(burst) if teams[i] is not None]
        if not known:
            continue
        order = [t for k, (_, t) in enumerate(known) if k == 0 or t != known[k - 1][1]]
        if len(order) > 2:
            continue                    # not two blocks: the names disagree with it, leave it
        first = order[0]
        last_first = max(p for p, t in known if t == first)
        first_second = min((p for p, t in known if t != first), default=None)
        for pos, i in enumerate(burst):
            if out[i] is not None:
                continue
            if pos < last_first:
                out[i] = first
            elif first_second is not None and pos > first_second:
                out[i] = order[1]
    return out


def _by_crest(evs: list[_Event], teams: list[str | None], start: dict[str, set[str]]) -> list[str | None]:
    exemplars: dict[str, list[np.ndarray]] = {"a": [], "b": []}
    for e in evs:
        hits = [k for k in ("a", "b") if _has(start[k], e.player)]
        if len(hits) == 1:
            exemplars[hits[0]].append(e.show.crest)
    if not all(exemplars.values()):
        return teams
    means = {k: np.mean(v, axis=0) for k, v in exemplars.items()}
    if float(np.abs(means["a"] - means["b"]).mean()) < CREST_MIN_GAP:
        return teams
    out = list(teams)
    for i, e in enumerate(evs):
        if out[i] is None:
            d = {k: float(np.abs(e.show.crest - means[k]).mean()) for k in ("a", "b")}
            near, far = sorted(d, key=d.get)
            if d[near] <= CREST_MARGIN * d[far]:
                out[i] = near
    return out


def teams_of(evs: list[_Event], det: Detected | None, same_club: bool) -> None:
    """Sets each event's team (see the module doc). Rules only fill unknown
    teams, so the loop ends."""
    start = {k: {c.name for c in t.cards if c.name} for k, t in (det.teams.items() if det else ())}
    for k in ("a", "b"):
        start.setdefault(k, set())
    teams: list[str | None] = [None] * len(evs)
    for _ in range(len(evs) + 1):
        new = _by_names(evs, start, teams)
        if not same_club:
            new = _by_crest(evs, new, start)
        new = _by_blocks(evs, new)
        if new == teams:
            break
        teams = new
    for e, t in zip(evs, teams, strict=True):
        e.team = t


def assign_roles(subs: list[Substitution], det: Detected | None) -> None:
    """Substitution.role: the role of player_out from the team's lineup cards
    (card.role, set once the report roles are matched), or from an earlier
    substitution of that team that brought player_out on."""
    for s in subs:
        s.role = None
    roles: dict[str, list[tuple[str, int | None]]] = {
        k: [(c.name, c.role) for c in t.cards if c.name] for k, t in (det.teams.items() if det else ())}
    for s in sorted(subs, key=lambda s: s.t):
        if s.team is None:
            continue
        known = roles.setdefault(s.team, [])
        s.role = next((r for n, r in reversed(known) if on_card(n, s.player_out)), None)
        known.append((s.player_in, s.role))


def parse(frames: list[Frame], det: Detected | None, same_club: bool = False) -> Found:
    evs = events(showings(frames))
    teams_of(evs, det, same_club)
    found = Found()
    for e in evs:
        if e.player_in is not None:
            found.substitutions.append(Substitution(e.show.t, None, e.team, e.player, e.player_in))
        else:
            found.incidents.append(Incident(e.show.t, None, e.show.kind, e.team, e.player))
    assign_roles(found.substitutions, det)
    return found


def same_club(rec: Recording) -> bool:
    """Both sides the same club (recordings.distinguish suffixes the codes -M / -V)."""
    a, b = rec.teams.values()
    return a.code.removesuffix("-M").removesuffix("-V") == b.code.removesuffix("-M").removesuffix("-V")


def detect(video: str, rec: Recording, det: Detected | None, refresh: bool = False) -> Found:
    found = parse(read(video, refresh), det, same_club(rec))
    items = [*found.substitutions, *found.incidents]
    if items:
        clock = hud.game_time(hud.clean(hud.read(video)), np.array([x.t for x in items]))
        for x, g in zip(items, clock, strict=True):
            x.game_s = None if np.isnan(g) else float(g)
    return found
