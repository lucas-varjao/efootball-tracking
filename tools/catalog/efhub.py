"""Playing styles from eFHUB (efhub.com), the pt-BR names the game uses.

The site embeds its translation dictionary (next-intl) in every page, and its
JS bundle holds the style ids and the positions each style fits. Writes
efhub.json next to this file; mkseed.py turns it into the catalogue seed.
usage: python3 tools/catalog/efhub.py"""

import json
import re
import urllib.request
from datetime import date
from pathlib import Path

SITE = "https://efhub.com"
UA = {"User-Agent": "Mozilla/5.0 (efootball-tracking catalogue refresh)"}


def get(path: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(SITE + path, headers=UA), timeout=30) as r:
        return r.read().decode("utf-8")


def messages(html: str) -> dict:
    """The next-intl dictionary from the page's flight data."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', html)
    flight = "".join(json.loads(c) for c in chunks)
    i = flight.index('"messages":{') + len('"messages":')
    return json.JSONDecoder().raw_decode(flight, i)[0]


def js_object(src: str) -> dict:
    """A JS object literal with plain keys and JSON values -> dict."""
    return json.loads(re.sub(r'([{,])\s*([A-Za-z_$][\w$]*|\d+)\s*:', r'\1"\2":', src))


def balanced(s: str, start: int) -> str:
    """The {...} literal that opens at s[start]."""
    depth = 0
    for i in range(start, len(s)):
        depth += {"{": 1, "}": -1}.get(s[i], 0)
        if depth == 0:
            return s[start:i + 1]
    raise ValueError("unbalanced literal")


def tables() -> tuple[dict, dict, dict, dict]:
    """(name by id, positions by id, defensive positions by id, message key by
    name) from the JS bundle of a player page."""
    home = get("/")
    player = re.search(r'href="(/players/\d+)"', home).group(1)
    pages = home + get(player)
    found: dict[str, object] = {}
    for chunk in sorted(set(re.findall(r'/_next/static/chunks/[0-9a-f]+\.js', pages))):
        js = get(chunk)
        if '"Goal Poacher":"goalPoacher"' in js:
            found["keys"] = js_object(balanced(js, js.rindex("{", 0, js.index('"Goal Poacher":"goalPoacher"'))))
        if '"PLAYING_STYLE_BY_ID"' in js:
            found["names"] = js_object(balanced(js, js.index("{", js.index('"PLAYING_STYLE_BY_ID"'))))
            exported = js.rindex(",t={...", 0, js.index('"DEFENSIVE_PLAYSTYLE_COMPATIBLE_POSITIONS_BY_ID"'))
            base = js_object(balanced(js, js.rindex("={0:[]", 0, exported) + 1))
            override = balanced(js, exported + 3).replace("...a,", "", 1)
            found["positions"], found["defensive"] = base, base | js_object(override)
    if len(found) < 4:
        raise SystemExit(f"style tables not found (got {sorted(found)}): the site changed")
    return found["names"], found["positions"], found["defensive"], found["keys"]


def main() -> None:
    pt = messages(get("/pt-BR"))
    names, positions, defensive, keys = tables()
    styles = []
    for sid, name in sorted(names.items(), key=lambda kv: int(kv[0])):
        key = keys.get(name)
        styles.append({
            "id": int(sid), "name_en": name, "message": key,
            "name": pt.get(key), "description": pt.get(f"playstyle_sheet_desc_{sid}", ""),
            "positions": positions.get(sid, []), "defensive_positions": defensive.get(sid, []),
        })
    team = {k: pt[k] for k in ("possessionGame", "quickCounter", "longBallCounter", "outWide", "longBall", "overload")}
    out = {"source": SITE, "fetched": date.today().isoformat(), "team_styles": team, "player_styles": styles}
    path = Path(__file__).with_name("efhub.json")
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    missing = [s["name_en"] for s in styles if not s["name"]]
    print(len(styles), "styles ->", path, "| without pt-BR name:", missing or "none")


if __name__ == "__main__":
    main()
