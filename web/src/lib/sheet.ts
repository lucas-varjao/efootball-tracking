// Catalogue and match sheet: the read-write part of the API (internal/app in Go).

export type Kind = 'team_style' | 'player_style' | 'position' | 'instruction';

export interface Item {
  kind: Kind;
  key: string;
  name: string;
  abbr: string; // positions: in-game abbreviation
  description: string;
  group: string; // player_style: phase attack|defence|both; position: line; instruction: attack|defence
  positions: string[]; // player_style: position keys it applies to
  target: '' | 'own' | 'opponent' | 'both'; // instruction
  active: boolean;
  sort: number;
}

export interface Player {
  name: string;
  number: number | null;
  position: string;
  style: string; // attacking playing style
  def_style: string; // defensive playing style (v6.0.0+)
  starter: boolean;
}

export interface Styles {
  style: string;
  def_style: string;
}

export interface TeamSheet {
  style: string;
  formation: string;
  coach: string;
  players: Player[];
}

export type SlotKey = 'attack1' | 'attack2' | 'defence1' | 'defence2';

export interface Instruction {
  slot: SlotKey;
  instruction: string;
  own_player: string;
  opp_player: string;
}

export interface Sheet {
  match_id: string;
  updated_at: string;
  own: TeamSheet;
  opp: TeamSheet;
  instructions: Instruction[];
  notes: string;
}

export interface SheetReply {
  saved: boolean;
  sheet: Sheet;
  known_styles: Record<string, Styles>;
}

export const KIND_LABEL: Record<Kind, string> = {
  team_style: 'Estilos de jogo do time',
  player_style: 'Estilos de jogo dos jogadores',
  position: 'Posições',
  instruction: 'Instruções individuais',
};

export const GROUP_LABEL: Record<string, string> = {
  attack: 'Ataque',
  midfield: 'Meio-campo',
  defence: 'Defesa',
  goalkeeper: 'Goleiro',
};

/** Which list a player style belongs to (its group): since v6.0.0 a player has one of each. */
export const PHASE_LABEL: Record<string, string> = {
  attack: 'Ofensivo',
  defence: 'Defensivo',
  both: 'Ofensivo e defensivo',
};

/** Player styles of one phase list (styles without a phase show in both). */
export const stylesOf = (catalog: Item[], phase: 'attack' | 'defence') =>
  catalog.filter((i) => i.kind === 'player_style' && (i.group === phase || i.group === 'both' || i.group === ''));

export const TARGET_LABEL: Record<string, string> = {
  own: 'um jogador meu',
  opponent: 'um adversário',
  both: 'meu jogador e um adversário',
};

export const SLOT_LABEL: Record<SlotKey, string> = {
  attack1: 'Ataque 1',
  attack2: 'Ataque 2',
  defence1: 'Defesa 1',
  defence2: 'Defesa 2',
};

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error((await res.text()).trim() || `${res.status}`);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

const itemPath = (kind: Kind, key: string) => `/api/catalog/${kind}/${encodeURIComponent(key)}`;
const sheetPath = (id: string) => `/api/matches/${encodeURIComponent(id)}/sheet`;

export const getCatalog = () => call<Item[]>('GET', '/api/catalog');
export const putItem = (it: Item) => call<Item>('PUT', itemPath(it.kind, it.key), it);
export const deleteItem = (kind: Kind, key: string) => call<void>('DELETE', itemPath(kind, key));
export const getSheet = (id: string) => call<SheetReply>('GET', sheetPath(id));
export const putSheet = (s: Sheet) => call<Sheet>('PUT', sheetPath(s.match_id), s);

/** A catalogue key from a name: lowercase ASCII words joined by "_". */
export function slug(name: string): string {
  return name
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_|_$/g, '');
}

export const emptyPlayer = (): Player => ({
  name: '',
  number: null,
  position: '',
  style: '',
  def_style: '',
  starter: true,
});
