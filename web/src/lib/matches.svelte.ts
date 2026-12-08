// The match list: labels, the filters of #/partidas (kept while the app is open) and the filtering itself.
import { setupFormation, type MatchSummary, type Result, type Team } from './api';

export const RESULT_LABEL: Record<Result, string> = { win: 'Vitória', draw: 'Empate', loss: 'Derrota' };
export const RESULT_SHORT: Record<Result, string> = { win: 'V', draw: 'E', loss: 'D' };

export type Opponent = 'cpu' | 'people';
export interface Filters {
  q: string;
  result: Result | 'none' | '';
  opponent: Opponent | '';
  month: string; // YYYY-MM, or '' for all
  sheet: 'done' | 'todo' | ''; // todo: no sheet or an incomplete one
}
export const emptyFilters = (): Filters => ({ q: '', result: '', opponent: '', month: '', sheet: '' });
export const filters = $state<Filters>(emptyFilters());

/** When the match was recorded, from its id (YYYY-MM-DD_HH-MM-SS); null for any other id. */
export function recordedAt(id: string): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})_(\d{2})-(\d{2})-(\d{2})$/.exec(id);
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]) : null;
}

export const monthKey = (id: string) => id.slice(0, 7);
export const monthLabel = (key: string) => {
  const d = recordedAt(`${key}-01_00-00-00`);
  return d ? d.toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' }) : 'Outras';
};
export const when = (id: string) =>
  recordedAt(id)?.toLocaleString('pt-BR', {
    weekday: 'short',
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }) ?? id;

export const side = (m: MatchSummary, s: Team['side']) => m.teams.find((t) => t.side === s);
export const own = (m: MatchSummary) => m.teams.find((t) => t.team === 'a');
export const rival = (m: MatchSummary) => m.teams.find((t) => t.team === 'b');
export const opponentKind = (m: MatchSummary): Opponent =>
  rival(m)?.played_by.trim().toUpperCase() === 'CPU' ? 'cpu' : 'people';

/** Why a score can come from the HUD (MatchSummary.score_source "hud"). */
export const HUD_SCORE_NOTE =
  'Sem a tela de fim de jogo (desistência ou gravação cortada): placar do HUD no fim da gravação. ' +
  'Numa desistência o placar oficial pode ser outro (3 x 0).';

/** The score of a match that went to extra time (MatchSummary.extra_time). */
export const EXTRA_TIME_NOTE = 'Placar depois da prorrogação';

/** "BAR 2 x 1 MUN", home first as on the scoreboard. */
export function scoreLine(m: MatchSummary): string {
  const [h, a] = [side(m, 'home')?.code ?? '?', side(m, 'away')?.code ?? '?'];
  return m.home_goals !== null ? `${h} ${m.home_goals} x ${m.away_goals} ${a}` : `${h} x ${a}`;
}

/** How far the match sheet is filled in, counting only Lucas's side: team style,
 *  formation, and every player's position, attacking and defensive styles. */
export type SheetState = 'done' | 'partial' | 'none';
export const sheetState = (m: MatchSummary): SheetState =>
  !m.sheet ? 'none' : m.sheet.missing.length ? 'partial' : 'done';
export const SHEET_LABEL: Record<SheetState, string> = {
  done: 'completa',
  partial: 'incompleta',
  none: 'não salva',
};
export const sheetNote = (m: MatchSummary): string =>
  !m.sheet
    ? 'Ficha da partida ainda não salva.'
    : m.sheet.missing.length
      ? `Ficha incompleta. Falta: ${m.sheet.missing.join('; ')}.`
      : 'Ficha completa: posições, estilos dos jogadores, estilo de jogo e formação do seu time.';

/** Share of the known possession that was Lucas's team's, 0..1; null when none was measured. */
export function ownPossession(m: MatchSummary): number | null {
  const total = m.possession_a_s + m.possession_b_s;
  return total > 0 ? m.possession_a_s / total : null;
}

const fold = (s: string) =>
  s
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase();

/** Every word of q must appear in a team code or name, formation or style, the opponent's player or the date. */
export function passes(m: MatchSummary, f: Filters): boolean {
  if (f.month && monthKey(m.id) !== f.month) return false;
  if (f.opponent && opponentKind(m) !== f.opponent) return false;
  if (f.result && (m.result ?? 'none') !== f.result) return false;
  if (f.sheet && (sheetState(m) === 'done') !== (f.sheet === 'done')) return false;
  const words = fold(f.q).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = fold(
    [
      ...m.teams.flatMap((t) => [t.code, t.name]),
      ...Object.values(m.setup).flatMap((s) => [setupFormation(s), s.style]),
      rival(m)?.played_by ?? '',
      when(m.id),
      m.id,
    ].join(' '),
  );
  return words.every((w) => hay.includes(w));
}

export interface MonthGroup {
  key: string;
  matches: MatchSummary[];
  tally: Record<Result, number>;
}

/** Matches grouped by month, in the order given (newest first). */
export function byMonth(list: MatchSummary[]): MonthGroup[] {
  const out: MonthGroup[] = [];
  for (const m of list) {
    const key = monthKey(m.id);
    let g = out.at(-1);
    if (g?.key !== key) out.push((g = { key, matches: [], tally: { win: 0, draw: 0, loss: 0 } }));
    g!.matches.push(m);
    if (m.result) g!.tally[m.result]++;
  }
  return out;
}
