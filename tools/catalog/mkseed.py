"""Researched catalogue (research.json, with sources) -> app seed, with the names
seen on the game's own screens in the recordings taking precedence.
usage: python3 tools/catalog/mkseed.py internal/app/catalog_seed.json"""
import json
import sys
from pathlib import Path

d = json.loads(Path(__file__).with_name("research.json").read_text())

# Seen in the recordings (pt-BR game UI), 2026-12-05.
TEAM_STYLE_NAMES = {"out_wide": "Por fora"}               # AVI x UDI lineup screen (Udinese)
POSITION_ABBR = {"LWF": "PTE", "RWF": "PTD"}               # AVI reserves list shows "PTE"
POSITION_NAMES = {"LWF": "Ponta esquerda", "RWF": "Ponta direita", "CMF": "Meio-campista",
                  "LMF": "Meia esquerda", "RMF": "Meia direita", "GK": "Goleiro", "CB": "Zagueiro",
                  "CF": "Centroavante"}
SEEN_ABBR = {"GO", "ZC", "LE", "LD", "VOL", "MLG", "MLE", "MLD", "MAT", "PTE", "SA", "CA"}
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
abbr_of = {p["key"]: POSITION_ABBR.get(p["key"], p["abbr"]) for p in d["positions"]}
by_old_abbr = {p["abbr"]: abbr_of[p["key"]] for p in d["positions"]}
key_of_abbr = {abbr_of[p["key"]]: p["key"].lower() for p in d["positions"]}

items = []
for i, s in enumerate(d["team_styles"]):
    items.append({"kind": "team_style", "key": s["key"], "name": TEAM_STYLE_NAMES.get(s["key"], s["name"]),
                  "description": s["description"], "active": True, "sort": i})
for i, p in enumerate(d["positions"]):
    a = abbr_of[p["key"]]
    items.append({"kind": "position", "key": p["key"].lower(), "abbr": a,
                  "name": POSITION_NAMES.get(p["key"], p["name"]), "group": p["line"],
                  "description": "" if a in SEEN_ABBR else "Sigla ainda não vista nas telas do jogo.",
                  "active": True, "sort": i})
for i, s in enumerate(d["player_styles"]):
    pos = [key_of_abbr[by_old_abbr.get(a, a)] for a in s["positions"]]
    desc = s["description"]
    if not s["verified_ptbr"]:
        desc += " (nome em pt-BR a confirmar no jogo)"
    items.append({"kind": "player_style", "key": s["key"], "name": s["name"], "group": s["group"],
                  "positions": pos, "description": desc, "active": True, "sort": i})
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
