<script lang="ts">
  // The processing queue: every recording copied into the inbox or reprocessed,
  // where it is, what the pipeline assumed, and the tail of its output.
  import { reprocess, type Job, type MatchSummary } from './api';
  import MatchData from './MatchData.svelte';
  import { isActive, STAGE_LABEL, STATE_LABEL, type Queue } from './queue.svelte';

  let { queue, matches }: { queue: Queue; matches: MatchSummary[] } = $props();

  let editing = $state('');
  let errors = $state<Record<string, string>>({});

  const when = (iso: string) =>
    iso ? new Date(iso).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
  const minutes = (j: Job) => {
    if (!j.started_at || !j.finished_at) return '';
    const s = (Date.parse(j.finished_at) - Date.parse(j.started_at)) / 1000;
    return s < 60 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`;
  };
  const title = (j: Job) => {
    const m = matches.find((x) => x.id === j.match_id);
    const [h, a] = ['home', 'away'].map((s) => m?.teams.find((t) => t.side === s)?.code);
    const date = j.match_id.replace('_', ' ').replaceAll('-', (c, i) => (i > 10 ? ':' : c));
    return m ? `${h} x ${a} · ${date}` : date;
  };

  async function again(j: Job, refresh: boolean) {
    errors[j.match_id] = '';
    try {
      queue.put(await reprocess(j.match_id, refresh));
    } catch (e) {
      errors[j.match_id] = (e as Error).message;
    }
  }
</script>

<section class="card">
  <h2>Processamento</h2>
  <p class="muted small">
    Copie a gravação (.mp4) para a pasta de entrada: ela entra na fila quando a cópia termina e vira relatório em
    alguns minutos. Uma gravação é processada por vez.
  </p>
  {#if queue.error}<p class="err small">Erro ao ler a fila: {queue.error}</p>{/if}
  {#if !queue.jobs.length}
    <p class="muted">Nenhuma gravação processada por aqui ainda.</p>
  {/if}
  <ul>
    {#each queue.jobs as j (j.match_id)}
      {@const report = j.state === 'done' && matches.some((m) => m.id === j.match_id)}
      <li class="job">
        <div class="head">
          <span class="badge {j.state}">{STATE_LABEL[j.state]}</span>
          <strong class="num">{title(j)}</strong>
          {#if j.state === 'running'}
            <span class="muted">{STAGE_LABEL[j.stage] ?? 'começando'}…</span>
          {/if}
          <span class="muted small grow">
            {j.source ? `de ${j.source}` : 'reprocessamento'}{j.refresh ? ' (do zero)' : ''} · na fila {when(j.queued_at)}
            {#if minutes(j)} · levou {minutes(j)}{/if}
          </span>
          {#if report}<a class="btn" href="#/{encodeURIComponent(j.match_id)}">Abrir relatório</a>{/if}
        </div>
        {#if j.state === 'no_match'}
          <p class="muted small">A gravação não tem uma partida com radar (menus, replay ou trecho curto).</p>
        {/if}
        {#if j.notes.length}
          <ul class="notes small">
            {#each j.notes as n, i (i)}<li>{n}</li>{/each}
          </ul>
        {/if}
        <div class="actions">
          {#if !isActive(j)}
            <button class="btn" onclick={() => again(j, false)}>Reprocessar</button>
            <button class="btn" onclick={() => again(j, true)} title="Extrai o radar e lê as telas de novo (mais lento)">Refazer do zero</button>
            <button class="btn" aria-expanded={editing === j.match_id} onclick={() => (editing = editing === j.match_id ? '' : j.match_id)}>
              Corrigir dados
            </button>
          {/if}
          {#if j.log}
            <details>
              <summary class="muted small">Saída do processamento</summary>
              <pre>{j.log}</pre>
            </details>
          {/if}
          {#if errors[j.match_id]}<span class="err small">{errors[j.match_id]}</span>{/if}
        </div>
        {#if editing === j.match_id}
          <div class="edit">
            <MatchData
              id={j.match_id}
              teams={matches.find((m) => m.id === j.match_id)?.teams}
              onqueued={(nj) => {
                queue.put(nj);
                editing = '';
              }}
            />
          </div>
        {/if}
      </li>
    {/each}
  </ul>
</section>

<style>
  h2 {
    font-size: 16px;
  }
  .small {
    font-size: 12px;
  }
  p.small {
    margin: 4px 0 12px;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .job {
    border-top: 1px solid var(--border);
    padding: 12px 0;
    display: grid;
    gap: 8px;
  }
  .head,
  .actions {
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
  }
  .grow {
    flex: 1;
  }
  a.btn {
    color: inherit;
    text-decoration: none;
  }
  .badge {
    font-size: 12px;
    font-weight: 600;
    border-radius: 999px;
    padding: 2px 10px;
    background: var(--surface-2);
    border: 1px solid var(--border);
  }
  .badge.running,
  .badge.queued {
    color: var(--team-a);
    border-color: var(--team-a);
  }
  .badge.done {
    color: #7bd88f;
    border-color: #3f7a4c;
  }
  .badge.failed {
    color: #ff8a80;
    border-color: #8a3b36;
  }
  .notes {
    list-style: disc;
    padding-left: 20px;
    color: #f0c674;
  }
  details {
    flex-basis: 100%;
  }
  pre {
    background: var(--surface-0);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 8px;
    max-height: 320px;
    overflow: auto;
    font-size: 12px;
    white-space: pre-wrap;
  }
  .edit {
    background: var(--surface-2);
    border-radius: 8px;
    padding: 12px;
  }
  .err {
    color: #ff8a80;
  }
</style>
