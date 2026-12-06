# efootball-tracking

Tracking de partidas de eFootball como se fossem partidas reais: posição dos 22
jogadores ao longo do jogo, formações com e sem bola, linhas, compactação,
eventos e padrões, para análise tática.

Projeto pessoal, sem afiliação com a Konami.

## Como funciona

Não existe API do jogo e mexer na memória do processo arrisca ban (anti-cheat).
Então tudo sai do vídeo da partida, gravado com o OBS e processado depois:

1. **Radar (minimapa do HUD):** os 22 jogadores vistos de cima, como pontos
   com as cores dos uniformes. Os pontos são achados pelo formato (disco com
   borda clara) e o time pela cor, aprendida em cada partida. Dá a posição de
   cada um em cada frame, sem homografia. É a base das métricas táticas.
2. **HUD:** placar e relógio por OCR, para alinhar o vídeo ao tempo de jogo.
3. **Telas do jogo:** escalação, formação e estatísticas pós-jogo por OCR.
4. **Vídeo principal (depois):** bola e eventos (passes, desarmes, finalizações).

## Roadmap

- [x] Gravação: perfil do OBS (`obs/`)
- [x] Prova de conceito: detecção dos pontos do radar por frame (`efb-radar`)
- [x] Gabarito revisado à mão (`groundtruth/`, `efb-gt`) e detector que
      funciona com qualquer cor de uniforme
- [ ] Detecção confiável em aglomerados (escanteios, bolas paradas)
- [x] MVP: tracking com os 22 em todo frame (pontos encobertos interpolados)
- [x] MVP: formação média de cada time, com e sem bola, por tempo
- [x] MVP: métricas de bloco (altura da linha, comprimento, largura, área)
- [x] MVP: posse de bola estimada e mapa de calor por função
- [x] MVP: dashboard (Go + Svelte) com campinho 2D
- [ ] Relógio e placar do HUD; descarte de replays e cortes de câmera
- [ ] Eventos e rede de passes
- [ ] Comparação entre partidas

## Relatório da partida

```sh
uv run efb-radar extract data/raw/<id>.mp4 -o data/positions/<id>.parquet  # ~6 min por partida
uv run efb-match build <id>      # tracking, análise e gravação em data/efb.sqlite (~10 s)
make serve                       # dashboard em http://127.0.0.1:8765
```

O dashboard mostra a posse por tempo, a formação média (com e sem a bola,
por tempo), o mapa de calor de cada função, as métricas de bloco e a evolução
delas ao longo da gravação, e a qualidade dos dados.

`uv run efb-match render <id> --start 440 --duration 8 -o data/debug/x.mp4`
desenha o tracking sobre o radar (círculo cheio: ponto visto; vazado: posição
interpolada).

O `build` também lê, por OCR, as telas de estatísticas do intervalo e do fim
de jogo (placar, posse, chutes, passes...; ~45 s, guardado em
`data/stats/`). O dashboard mostra essas estatísticas e a posse do jogo ao
lado da estimada; o painel de qualidade traz a diferença.

Erro da posse estimada contra a do jogo (1º tempo / partida): Avispa x
Udinese +1,4 / +3,0 pontos; Barcelona x Barcelona (online) −4,3 / −5,0. As
formações sem a bola batem com a tela de escalação.

## Gravação

O jogo roda no CachyOS (Steam/Proton), no monitor DP-1 (1920x1080). O perfil
`eFootball` grava:

- 1920x1080 a 60 fps, sem reescala (o radar precisa de todos os pixels)
- NVENC AV1, qualidade constante (CQP 20), um keyframe por segundo
- MP4 híbrido (não corrompe se o OBS ou o jogo cair), com o áudio do jogo
- em `~/Vídeos/efootball/`

Instalar (com o OBS fechado):

```sh
obs/install.sh            # --force para sobrescrever
```

Na primeira abertura o OBS pede a tela a compartilhar: escolha o DP-1.

No HUD do jogo, deixe o radar ligado (fica na parte de baixo da tela).

Cada gravação entra em `recordings.toml`: times, cores no radar, quem jogou e
o que ela tem (escanteio, partida completa...). No devbox o arquivo vira
`data/raw/<id>.mp4`, com `<id>` = data e hora do nome do OBS
(`2026-12-05_15-26-09`).

## Extração do radar

Roda no devbox (Python via [uv](https://docs.astral.sh/uv/), ffmpeg com AV1):

```sh
uv run efb-radar extract data/raw/<id>.mp4 -o data/positions/<id>.parquet \
    --debug-video data/debug/<id>-radar.mp4
uv run efb-radar snap data/raw/<id>.mp4 --at 100 -o data/debug/quadro.png
```

Na primeira vez, as cores dos dois times são aprendidas da própria gravação
(`data/palettes/<id>.json`). O time `a` é o do jogador que você controla.

O Parquet tem uma linha por ponto por frame: `frame`, `t` (s), `kind`
(`a`, `b`, `ball`, `selected`), posição no radar (`x_px`, `y_px`), no campo em
metros (`x_m` 0–105 da esquerda para a direita da tela, `y_m` 0–68 de cima
para baixo; aproximado, o radar não é desenhado em escala exata) e `score`
(quanto da borda do ponto apareceu). Só entram os frames com o radar na tela.

## Qualidade da detecção

`uv run efb-gt eval` compara o detector com o gabarito revisado à mão;
`uv run pytest` falha se algum número piorar.
