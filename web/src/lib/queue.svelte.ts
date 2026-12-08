// The processing queue as the dashboard sees it: polled every few seconds while
// something is queued or running, and slower otherwise (a recording can arrive
// in the inbox at any time).

import { listJobs, type Job, type JobState } from './api';

const ACTIVE_MS = 4000;
const IDLE_MS = 20000;

export const STATE_LABEL: Record<JobState, string> = {
  queued: 'Na fila',
  running: 'Processando',
  done: 'Pronta',
  failed: 'Falhou',
  no_match: 'Sem partida',
};

/** What efb-match process is doing at each "@stage". */
export const STAGE_LABEL: Record<string, string> = {
  radar: 'extraindo o radar do vídeo',
  tracking: 'analisando os movimentos',
  telas: 'lendo as telas do jogo',
  analise: 'montando a análise tática',
  gravando: 'gravando o relatório',
};

export const isActive = (j: Job) => j.state === 'queued' || j.state === 'running';

export class Queue {
  jobs = $state<Job[]>([]);
  error = $state('');
  active = $derived(this.jobs.filter(isActive).length);
  #loaded = false;
  #timer: ReturnType<typeof setTimeout> | undefined;
  #ondone: (ids: string[]) => void;

  /** ondone gets the matches whose processing just ended well. */
  constructor(ondone: (ids: string[]) => void) {
    this.#ondone = ondone;
  }

  job = (id: string) => this.jobs.find((j) => j.match_id === id);

  async refresh() {
    try {
      const next = await listJobs();
      const before = new Map(this.jobs.map((j) => [j.match_id, j]));
      const done = next.filter((j) => j.state === 'done' && before.get(j.match_id)?.finished_at !== j.finished_at);
      this.jobs = next;
      this.error = '';
      if (this.#loaded && done.length) this.#ondone(done.map((j) => j.match_id));
      this.#loaded = true;
    } catch (e) {
      this.error = (e as Error).message;
    }
  }

  // One timer at most: every tick ends by replacing it.
  #schedule(ms: number) {
    clearTimeout(this.#timer);
    if (!this.#stopped) this.#timer = setTimeout(this.#tick, ms);
  }
  #stopped = true;
  #tick = async () => {
    await this.refresh();
    this.#schedule(this.active ? ACTIVE_MS : IDLE_MS);
  };

  /** Polls until the returned function is called. */
  start(): () => void {
    this.#stopped = false;
    this.#tick();
    return () => {
      this.#stopped = true;
      clearTimeout(this.#timer);
    };
  }

  /** Replaces one job (after queueing it) and polls soon. */
  put(j: Job) {
    const i = this.jobs.findIndex((x) => x.match_id === j.match_id);
    this.jobs = i < 0 ? [j, ...this.jobs] : this.jobs.with(i, j);
    this.#schedule(1000);
  }
}
