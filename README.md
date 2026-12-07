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
3. **Telas do jogo:** escalação (com as imagens das cartas e dos técnicos),
   formação, instruções individuais e estatísticas por OCR.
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
- [x] Escalações lidas das telas do jogo: técnicos, cartas (com imagem),
      estilo do time, formações, números e instruções individuais
- [x] Ficha da partida (jogadores, estilos, posições, marcação pressão,
      instruções de ataque) e catálogo editável de estilos e instruções
- [ ] Estilos de jogo dos jogadores lidos da tela de detalhes da carta
- [ ] Ficha por tempo (mudanças no intervalo) e substituições
- [ ] Análise por instrução (ex.: mapa de calor de quem recebeu "Defensivo")
- [x] Relógio e placar do HUD (minuto de cada lance e dos gols)
- [x] Bola parada fora de todas as médias; transições (logo após ganhar ou
      perder a bola)
- [x] Eventos (passes, perdas, recuperações, entradas no último terço e na
      área), sequências de posse e rede de passes
- [x] Métricas táticas: espaço entre linhas, pressão na bola, jogadores atrás
      da bola, altura do bloco, controle de espaço, corredores
- [x] Tracks a 10 Hz guardados e replay 2D de cada lance no dashboard
- [ ] Substituições (HUD) e números por jogador
- [ ] Escala do radar calibrada e métricas físicas (distância, velocidade)
- [x] Processamento automático: pasta de entrada, fila e correções no app;
      deploy no cluster (ef.lvarjao.dev)
- [ ] Comparação entre partidas

## Relatório da partida

Copie a gravação para a pasta de entrada (`/mnt/hdd/efootball/entrada` no
cluster, `data/inbox` com `make serve`). Quando a cópia termina, o dashboard põe a
gravação na fila e, em uns 8 minutos, a partida aparece analisada em
https://ef.lvarjao.dev. Os times, as siglas, o lado em que você jogou e as
cores do radar saem da própria gravação; o que não deu para ler aparece como
aviso na partida, e "Corrigir times, lado ou adversário" reprocessa com as
correções. A página Processamento mostra a fila, a etapa de cada gravação e a
saída de cada processamento, e permite reprocessar.

No cachyos, `scripts/send-recordings.sh` faz a rodada inteira:
- copia as gravações novas do OBS e confere cada cópia antes de a fila vê-la;
- espera o processamento;
- mostra o resultado de cada partida: lado, placar e de onde ele veio, avisos e
  a comparação com as telas do jogo.

Com `--delete`, apaga do cachyos as gravações já processadas cuja cópia na
devbox é idêntica. A cópia da devbox não tem backup.

À mão, na devbox:

```sh
make serve                       # dashboard + fila em http://127.0.0.1:8765, entrada em data/inbox
uv run efb-match process <id>    # o que a fila roda: radar (~6 min) e relatório
uv run efb-match build <id>      # refaz o relatório a partir do radar já extraído (~1 min)
```

O dashboard mostra a posse por tempo, a formação média (com e sem a bola,
por tempo), o mapa de calor de cada função, as métricas de bloco e a evolução
delas ao longo da gravação, e a qualidade dos dados.

Também mostra a análise tática e os eventos:
- **Métricas:** espaço entre linhas, pressão na bola, altura do bloco,
  controle de espaço e corredores.
- **Mapas:** rede de passes por função e mapa de recuperações e perdas.
- **Lances:** linha do tempo com o minuto do jogo, lido do relógio do HUD.
  Clicar num lance abre o replay 2D dos 22 jogadores, a partir dos tracks a
  10 Hz guardados.

Todas as médias são só de bola rolando: o tempo de bola parada, da
interrupção até a cobrança, fica de fora.

O painel de qualidade compara os passes detectados com os da tela de
estatísticas do jogo. Também confere se os gols lidos no HUD batem com o
placar.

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

### Escalações

O `build` também lê as telas de antes do jogo: a escalação dos dois times
(cartas, nomes, posições), técnico, estilo de jogo do time, formação com e
sem a bola, números da lista de titulares e os quatro slots de instrução
individual (ataque 1/2, defesa 1/2), com o alvo da marcação pressão. Vale o
que estava configurado no apito inicial; o que muda depois (por exemplo o
estilo trocado no último segundo do menu) aparece como mudança, com o tempo.
As imagens das cartas e dos técnicos ficam em `data/media/<id>/` e aparecem
no dashboard, também como rostos na formação média.

Cada carta é identificada pela arte (rosto e fundo), não pelo nome: o mesmo
jogador tem várias versões de carta, com estilos diferentes, e o OCR corta
nomes. O `build` compara a arte com o registro de cartas já vistas (tabela
`cards`) e dá à carta o mesmo id quando é a mesma versão; overall, posição,
seta de condição, bandeira/escudo e capitão ficam de fora da comparação.
`uv run efb-match cards-check` confere os ids gravados com as cartas
revisadas à mão em `groundtruth/cards/`.

### Ficha da partida

Na aba **Ficha da partida** de cada análise ficam as informações que o vídeo
não dá ou que precisam de confirmação: jogadores usados com posição e os
dois estilos de jogo (ofensivo e defensivo, como no jogo desde a v6), estilo
do time e formação dos dois lados, e as instruções individuais (quem recebeu
"Defensivo" nos slots de ataque, em quem foi a marcação pressão). Antes de
salvar, a ficha vem preenchida com o que foi lido das telas; os estilos dos
seus jogadores vêm da última ficha com a mesma carta (a miniatura ao lado do
nome mostra qual), não do nome.

O **catálogo** (`#/catalogo`) guarda estilos de time, estilos de jogador,
posições e instruções em pt-BR e pode ser editado no app quando a Konami
lançar novos. Os estilos de jogador (nomes, descrições, posições e se são
ofensivos ou defensivos) vêm do [eFHUB](https://efhub.com) (`uv run python
tools/catalog/efhub.py` atualiza); o resto, de uma pesquisa com fontes
(`tools/catalog/research.json`). Os nomes vistos nas telas do jogo têm
prioridade. Os dados digitados ficam em `data/efb-app.sqlite`.

`uv run efb-match lineup <id>` mostra o que foi lido das telas de escalação
sem refazer o relatório (`--frames`, `--at <s>` para depurar).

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

Depois da partida, copie a gravação para a pasta de entrada (veja "Relatório
da partida"). O app a guarda como `raw/<id>.mp4`, com `<id>` = data e hora do
nome do OBS (`2026-12-05_15-26-09`). As primeiras gravações têm os times
escritos à mão em `recordings.toml`; as novas não precisam.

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
