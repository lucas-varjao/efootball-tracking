<script lang="ts">
  import type { ClockRead, Frame, MatchEvent, Team } from './api';
  import { gameMinute } from './clock';
  import { EVENT_LABEL } from './eventData';
  import { clock as mmss } from './format';
  import ReplayPitch from './ReplayPitch.svelte';
  import { shownAt } from './replayFrame';

  interface Props {
    frames: Frame[]; // never empty
    hz: number;
    event: MatchEvent;
    teams: Team[];
    names: Map<string, string>;
    clock: ClockRead[];
    /** Recording time on screen, so the events strip can show a playhead. */
    ontime?: (t: number) => void;
  }
  let { frames, hz, event, teams, names, clock, ontime }: Props = $props();

  const SPEEDS = [0.5, 1, 2];
  let last = $derived(frames.length - 1);
  let pos = $state(0); // fractional frame index
  let playing = $state(true);
  let speed = $state(1);

  let shown = $derived(shownAt(frames, pos));
  // First frame at or after the event: where the scrub bar marks it.
  // An event at a radar cut (a goal) comes after every loaded frame: its tick goes at the end.
  let eventAt = $derived.by(() => {
    const i = frames.findIndex((f) => f.t_s >= event.t_s);
    return i < 0 ? frames.length - 1 : i;
  });
  let minute = $derived(gameMinute(clock, shown.t_s, shown.half));

  function seek(p: number) {
    pos = Math.min(Math.max(0, p), last);
    ontime?.(shownAt(frames, pos).t_s);
  }

  // The loop reads speed and pos inside the callback, so only `playing` restarts it.
  $effect(() => {
    if (!playing) return;
    let prev = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const dt = (now - prev) / 1000;
      prev = now;
      seek(pos + dt * speed * hz);
      if (pos >= last) playing = false;
      else raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  });

  function toggle() {
    if (!playing && pos >= last) seek(0);
    playing = !playing;
  }
  function step(n: number) {
    playing = false;
    seek(Math.round(pos) + n);
  }
</script>

<div class="player">
  <div class="head">
    <strong class="minute num">{minute ?? mmss(shown.t_s)}</strong>
    <span class="muted small num">gravação {mmss(shown.t_s)}</span>
    <span class="muted small">· {EVENT_LABEL[event.type]}</span>
  </div>
  <ReplayPitch {shown} {teams} {names} {event} />
  <div class="controls">
    <button class="btn" onclick={() => step(-hz)} aria-label="Voltar 1 segundo" title="Voltar 1 s">«</button>
    <button class="btn" onclick={() => step(-1)} aria-label="Quadro anterior" title="Quadro anterior">‹</button>
    <button class="btn primary play" onclick={toggle}>
      {playing ? 'Pausar' : pos >= last ? 'Repetir' : 'Reproduzir'}
    </button>
    <button class="btn" onclick={() => step(1)} aria-label="Próximo quadro" title="Próximo quadro">›</button>
    <button class="btn" onclick={() => step(hz)} aria-label="Avançar 1 segundo" title="Avançar 1 s">»</button>
    <div class="seg" role="group" aria-label="Velocidade">
      {#each SPEEDS as s (s)}
        <button aria-pressed={speed === s} onclick={() => (speed = s)}>{s.toLocaleString('pt-BR')}x</button>
      {/each}
    </div>
  </div>
  <div class="scrub">
    <input
      type="range"
      min="0"
      max={last}
      step="any"
      value={pos}
      aria-label="Posição do replay"
      oninput={(e) => {
        playing = false;
        seek(e.currentTarget.valueAsNumber);
      }}
    />
    <span class="at" style:left="{(eventAt / Math.max(1, last)) * 100}%" title="Momento do evento"></span>
  </div>
</div>

<style>
  .player {
    display: grid;
    gap: 8px;
  }
  .head {
    display: flex;
    gap: 10px;
    align-items: baseline;
  }
  .minute {
    font-size: 20px;
  }
  .small {
    font-size: 12px;
  }
  .controls {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
    align-items: center;
  }
  .controls .seg {
    margin-left: auto;
  }
  .play {
    min-width: 96px;
  }
  .scrub {
    position: relative;
  }
  .scrub input {
    width: 100%;
    margin: 0;
    padding: 0;
    accent-color: var(--team-a);
  }
  /* Tick under the track at the event's moment. */
  .at {
    position: absolute;
    bottom: -3px;
    width: 2px;
    height: 7px;
    margin-left: -1px;
    background: #fff;
    pointer-events: none;
  }
</style>
