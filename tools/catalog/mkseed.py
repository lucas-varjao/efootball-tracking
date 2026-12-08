"""Catalogue seed of the dashboard (internal/app/catalog_seed.json).

Sources, strongest first: names seen on the game's own screens in the
recordings; eFHUB (efhub.json, from efhub.py: pt-BR names, descriptions and
fitting positions of the playing styles, as the game shows them); the earlier
research with sources (research.json) for the rest.
usage: python3 tools/catalog/mkseed.py internal/app/catalog_seed.json"""
import json
import sys
from pathlib import Path

here = Path(__file__).parent
d = json.loads((here / "research.json").read_text())
hub = json.loads((here / "efhub.json").read_text())

# Seen in the recordings (pt-BR game UI), 2026-12-05.
TEAM_STYLE_NAMES = {"out_wide": "Por fora"}               # AVI x UDI lineup screen (Udinese)
POSITION_ABBR = {"LWF": "PTE", "RWF": "PTD"}               # AVI reserves list shows "PTE"
POSITION_NAMES = {"LWF": "Ponta esquerda", "RWF": "Ponta direita", "CMF": "Meio-campista",
                  "LMF": "Meia esquerda", "RMF": "Meia direita", "GK": "Goleiro", "CB": "Zagueiro",
                  "CF": "Centroavante"}
# Seen on game screens, or given by eFHUB's pt-BR position names (PTD).
SEEN_ABBR = {"GO", "ZC", "LE", "LD", "VOL", "MLG", "MLE", "MLD", "MAT", "PTE", "PTD", "SA", "CA"}
INSTRUCTION = {   # BAR x BAR individual-instructions screens
    "tight_marking": ("Marcação pressão",
                      ("O adversário selecionado será alvo de marcação mais apertada do que o normal, "
                       "com o marcador sendo alterado de acordo com a posição. Espaços podem se abrir à "
                       "medida que os jogadores vão atrás do adversário que estão tentando marcar. "
                       "Essa instrução só pode ser definida na partida."), "opponent"),
    "man_marking": ("Marcação individual", None, "both"),
    "counter_target": ("Pivô contra-ataque", None, "own"),
    "defensive": ("Defensivo", None, "own"),
    "deep_line": ("Defesa recuada", None, "own"),      # removed in v6.0.0
    "attacking": ("Ofensiva", None, "own"),            # removed in v6.0.0
}
TEAM_STYLE_HUB = {"possession_game": "possessionGame", "quick_counter": "quickCounter",
                  "long_ball_counter": "longBallCounter", "out_wide": "outWide", "long_ball": "longBall",
                  "overload": "overload"}

# eFHUB style id -> catalogue key (keys of the first seed are kept).
STYLE_KEY = {
    1: "goal_poacher", 2: "dummy_runner", 3: "fox_in_the_box", 4: "prolific_winger", 5: "classic_no_10",
    6: "hole_player", 7: "box_to_box", 8: "anchor_man", 9: "destroyer", 10: "extra_frontman",
    11: "offensive_full_back", 12: "defensive_full_back", 13: "deep_lying_forward", 14: "creative_playmaker",
    15: "build_up", 16: "offensive_goalkeeper", 17: "defensive_goalkeeper", 18: "roaming_flank",
    19: "cross_specialist", 20: "orchestrator", 21: "full_back_finisher", 22: "target_man", 23: "press_back",
    24: "front_line_pressure", 25: "front_line_poacher", 26: "attack_outlet", 27: "all_action_defender",
    28: "pass_disruptor", 29: "covering_role", 30: "high_line_master", 31: "tough_marker",
    32: "deep_defender", 33: "sweeper_goalkeeper", 34: "build_up_goalkeeper", 35: "high_line_goalkeeper",
}
# Since v6.0.0 a player has an attacking and a defensive playing style. Which
# list each style belongs to, from eFHUB player pages (playingStyle vs
# playingStyleDefensive, 45 players, 2026-12-06) and its tables: the Destroyer
# has positions in both lists; the Box-to-Box and the Anchor Man are in both
# on the game's screens.
DEFENSIVE = {16, 17, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33}
BOTH = {7, 8, 9}
# In both lists on the game's screens, for every position; not in eFHUB's tables.
BASIC = {"kind": "player_style", "key": "basic", "name": "Básico", "group": "both",
         "description": "Estilo padrão, sem especialização; vale para qualquer posição.", "active": True}

abbr_of = {p["key"]: POSITION_ABBR.get(p["key"], p["abbr"]) for p in d["positions"]}

items = []
for i, s in enumerate(d["team_styles"]):
    name = TEAM_STYLE_NAMES.get(s["key"]) or hub["team_styles"].get(TEAM_STYLE_HUB.get(s["key"], "")) or s["name"]
    items.append({"kind": "team_style", "key": s["key"], "name": name,
                  "description": s["description"], "active": True, "sort": i})
for i, p in enumerate(d["positions"]):
    a = abbr_of[p["key"]]
    items.append({"kind": "position", "key": p["key"].lower(), "abbr": a,
                  "name": POSITION_NAMES.get(p["key"], p["name"]), "group": p["line"],
                  "description": "" if a in SEEN_ABBR else "Sigla ainda não vista nas telas do jogo.",
                  "active": True, "sort": i})


def phase(sid: int) -> str:
    return "both" if sid in BOTH else "defence" if sid in DEFENSIVE else "attack"


items.append({**BASIC, "positions": [p["key"].lower() for p in d["positions"]], "sort": 0})
styles = sorted(hub["player_styles"], key=lambda s: ({"attack": 0, "both": 1, "defence": 2}[phase(s["id"])], s["id"]))
for i, s in enumerate(styles, start=1):
    sid = s["id"]
    positions = s["defensive_positions"] if phase(sid) != "attack" else s["positions"]
    desc = s["description"] or "Sem descrição no eFHUB."
    if not positions:
        desc += " Sem posições no eFHUB: confira no jogo antes de ativar."
    items.append({"kind": "player_style", "key": STYLE_KEY[sid], "name": s["name"], "group": phase(sid),
                  "positions": [p.lower() for p in positions], "description": desc,
                  "active": bool(positions), "sort": i})
for i, s in enumerate(d["instructions"]):
    name, desc, target = INSTRUCTION.get(s["key"], (s["name"], None, "own" if s["side"] == "attack" else "opponent"))
    desc = desc or s["description"]
    if s["key"] not in INSTRUCTION and s.get("status") != "removed" and not s["verified_ptbr"]:
        desc += " (nome em pt-BR a confirmar no jogo)"
    items.append({"kind": "instruction", "key": s["key"], "name": name, "group": s["side"],
                  "target": target, "description": desc, "active": s.get("status") != "removed",
                  "sort": i})
for it in items:
    it.setdefault("abbr", "")
    it.setdefault("group", "")
    it.setdefault("positions", [])
    it.setdefault("target", "")
Path(sys.argv[1]).write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1))
print(len(items), "items")
