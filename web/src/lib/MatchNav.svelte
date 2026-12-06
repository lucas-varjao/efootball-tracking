<script lang="ts">
  // The open match in the header: the older and newer ones beside it, and the way back to the list.
  import type { MatchSummary } from './api';
  import { RESULT_LABEL, scoreLine, when } from './matches.svelte';

  let { matches, id, onpick }: { matches: MatchSummary[]; id: string; onpick: (id: string) => void } = $props();

  // matches is newest first.
  const i = $derived(matches.findIndex((m) => m.id === id));
  const current = $derived(matches[i]);
  const older = $derived(matches[i + 1]);
  const newer = $derived(i > 0 ? matches[i - 1] : undefined);
</script>

<nav class="match" aria-label="Partida">
  <button class="btn" disabled={!older} onclick={() => older && onpick(older.id)} title={older && `${scoreLine(older)} · ${when(older.id)}`}>
    ← Anterior
  </button>
  {#if current}
    <span class="current num">
      <strong>{scoreLine(current)}</strong>
      <span class="muted">· {when(current.id)}{current.result ? ` · ${RESULT_LABEL[current.result]}` : ''}</span>
    </span>
  {/if}
  <button class="btn" disabled={!newer} onclick={() => newer && onpick(newer.id)} title={newer && `${scoreLine(newer)} · ${when(newer.id)}`}>
    Próxima →
  </button>
  <a href="#/partidas">Todas as partidas</a>
</nav>

<style>
  .match {
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
  }
  .current {
    padding: 0 4px;
  }
  a {
    color: var(--team-a);
  }
</style>
