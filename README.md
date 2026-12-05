# efootball-tracking

Tracking de partidas de eFootball como se fossem partidas reais: posição dos 22
jogadores ao longo do jogo, formações com e sem bola, linhas, compactação,
eventos e padrões, para análise tática.

Projeto pessoal, sem afiliação com a Konami.

## Como funciona

Não existe API do jogo e mexer na memória do processo arrisca ban (anti-cheat).
Então tudo sai do vídeo da partida, gravado com o OBS e processado depois:

1. **Radar (minimapa do HUD):** os 22 jogadores vistos de cima, como pontos
   coloridos. Segmentação por cor dá a posição de cada um em cada frame, sem
   detector nem homografia. É a base das métricas táticas.
2. **HUD:** placar e relógio por OCR, para alinhar o vídeo ao tempo de jogo.
3. **Telas do jogo:** escalação, formação e estatísticas pós-jogo por OCR.
4. **Vídeo principal (depois):** bola e eventos (passes, desarmes, finalizações).

## Roadmap

- [x] Gravação: perfil do OBS (`obs/`)
- [x] Prova de conceito: detecção dos pontos do radar por frame (`efb-radar`)
- [ ] MVP: identidade de cada jogador entre frames, recuperando os pontos
      encobertos, para ter os 22 em todo frame
- [ ] Posição média e formação de cada time, com e sem bola
- [ ] Métricas de bloco: altura da linha, largura, compactação, distância entre linhas
- [ ] Relógio e placar do HUD; descarte de replays e cortes de câmera
- [ ] Eventos e rede de passes
- [ ] Dashboard (Go + Svelte) com campinho 2D e comparação entre partidas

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

## Extração do radar

Roda no devbox (Python via [uv](https://docs.astral.sh/uv/), ffmpeg com AV1):

```sh
uv run efb-radar extract data/raw/PARTIDA.mp4 -o data/positions/PARTIDA.parquet \
    --debug-video data/debug/PARTIDA-radar.mp4
uv run efb-radar snap data/raw/PARTIDA.mp4 --at 100 -o data/debug/quadro.png
```

O Parquet tem uma linha por ponto por frame: `frame`, `t` (s), `kind`
(`cyan`, `magenta`, `ball`, `selected`), posição no radar (`x_px`, `y_px`) e
no campo em metros (`x_m` 0–105 da esquerda para a direita da tela, `y_m` 0–68
de cima para baixo). Só entram os frames com o radar na tela.
