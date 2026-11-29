# Jornada de saves

A sessão gerenciada acompanha as gravações do jogo lançado pelo EmuAtlas. Cada versão recebe sequência, data, horário, identidade do conteúdo, hash, tempo observado e uma imagem quando o emulador a disponibiliza. O monitor acompanha a duração do processo do emulador.

## Usar durante o jogo

| Ação | Mouse e teclado | Gamepad P1, nomes lógicos SDL |
| --- | --- | --- |
| Abrir as gravações | Clique no cartão esquerdo ou use Ctrl + Shift + J | Select + Y |
| Gravar o estado atual | Clique em Gravar ou use F2 com o painel em foco | Solte Select + Y e pressione Y com o painel aberto |
| Percorrer | Roda do mouse ou ↑/↓ | Direcional ou analógico esquerdo |
| Retomar | Clique no cartão ou Enter | A |
| Favoritar | Coração ou F | X |
| Editar marcações | ••• | Start |
| Fechar | × ou Esc | B |
| Exportar planilha | CSV no rodapé | Use o mouse |

A legenda persistente durante o jogo mostra **P1 Select + Y** e **Ctrl + Shift + J**, inclusive antes da primeira gravação e em janelas sem margem lateral. O cartão compacto destaca um favorito, ou a gravação mais recente. A lista expandida mostra cinco cartões e oferece rolagem. Favoritos vêm primeiro, ordenados do mais recente ao mais antigo dentro do grupo. As demais gravações seguem a mesma ordem temporal. A numeração representa a sequência de versões observadas daquele jogo/core.

As marcações incluem Chefe, Final, Hiperdesafio, Descoberta, Marco, Treino e Fase 1–9999. O editor aceita uma nota de até 500 caracteres. Abrir o histórico solicita pausa imediatamente. Fechar sem carregar só libera a pausa iniciada pelo histórico. Enquanto a lista captura a entrada, o roteador neutraliza as portas do jogo e exige soltura dos comandos ao retornar.

O cartão de saves ocupa a lateral esquerda, dimensionada pela janela e pela proporção da captura. Em janelas sem margem estimada, uma pequena entrada Saves abre a lista. O painel de controles do RetroArch usa apenas a margem direita estimada pelo modo de vídeo e fica oculto quando ela é insuficiente. Durante a retomada, o thumbnail do state fica fixo na área renderizada com a geometria OpenGL do perfil gerenciado. Se a captura faltar ou a sessão usar uma geometria que não pode ser determinada, o carregamento usa a tela do emulador em pausa.

## Armazenamento portátil

```text
emulator/data/RetroArch/
├── saves/                          # Saves de bateria correntes do core
├── states/                         # States correntes e slots progressivos
│   └── journey/<game_id>/
│       ├── history.sqlite3         # Sequência, relações, favoritos, tags e sessões
│       ├── monitor.lock            # Exclusão entre monitores do mesmo jogo/core
│       ├── objects/<sha256>.*      # Versões dos bytes nativos
│       ├── previews/00000001.png   # Imagem e metadados imutáveis EmuAtlas
│       └── sessions/<operation>/session.cfg
└── screenshots/                    # Galeria nativa configurada
outputs/.../operations/<session>/    # Diagnóstico, resumo e exportações CSV
```

O identificador é derivado da plataforma, caminho relativo da entrada de lançamento e nome do core. Extensões `.so` e `.dll` convergem para a mesma identidade. Os registros internos usam caminhos relativos à instalação. O launcher recalcula os caminhos de execução ao abrir em outra raiz.

SQLite mantém os dados mutáveis e as relações. Cada PNG incorpora um bloco textual comprimido `EmuAtlas`, com os dados imutáveis conhecidos na captura. Os arquivos nativos preservados mantêm seus bytes originais e são compartilhados por SHA-256 quando idênticos dentro do mesmo jogo/core e função. Saves de bateria podem incluir o `.rtc` adjacente como dependência. Favoritos, tags e notas são consultados no SQLite.

A exportação CSV UTF-8 com BOM abre em planilhas. Inclui sequência, data, tipo, tempos, favorito, tags, fase, nota, origem, caminho preservado, imagem, hash, origem da medição e dependências. Campos textuais recebem proteção contra interpretação como fórmula. CSV é uma projeção regenerável. A fonte de consulta é o SQLite.

```bash
python3 tools/roms/save_journey.py --system-id sms \
  --rom 'roms/sms/Meu Jogo.sms' --core genesis_plus_gx_libretro \
  --export-csv outputs/minha-jornada.csv
```

## Captura e fidelidade dos dados

O monitor usa o stdin privado do processo filho. O perfil efêmero habilita comandos, thumbnails, slots progressivos, ausência de poda e flush de bateria a cada cinco segundos. `config_save_on_exit=false` mantém essas opções restritas à sessão. A configuração de screenshots e os atalhos nativos continuam disponíveis pela configuração vigente.

Gravar envia `SAVE_STATE` ao processo monitorado. A interface só confirma a ação depois que o monitor encontra e valida os bytes nativos gravados. Se a confirmação não chegar no prazo, a interface informa isso e o monitor continua acompanhando a sessão.

As pastas de saves/states são observadas a cada 750 ms, com estabilização e verificação integral do arquivo. O monitor reconhece os nomes exatos do conteúdo e os caminhos declarados pelo RetroArch dentro das raízes canônicas. Arquivos existentes são importados gradualmente. A troca de conteúdo pelo menu interno suspende a captura da entrada original.

| Informação | Evidência e limite |
| --- | --- |
| Data e hora do save | mtime do arquivo, com fuso horário registrado |
| Número e anterior | Sequência transacional do histórico daquele jogo/core |
| Tempo de sessão e acumulado | Intervalos observados com GET_STATUS PLAYING, desde o início do monitoramento |
| Imagem do state | Thumbnail nativo associado à versão, completamente decodificado |
| Imagem do save de bateria | Thumbnail do state acompanhante, com diferença temporal registrada, ou screenshot posterior à gravação |
| Identidade | Caminho original, conteúdo lançado, hash do core e SHA-256 do conteúdo até 64 MiB, ou CRC reportado e assinatura do arquivo |
| Arquivos antigos | Tempo anterior e core de criação desconhecidos, explicitados no registro |
| Fase, chefe e progresso | Classificação manual do usuário |

O salvamento interno só fica visível ao monitor quando o core o grava em disco. Várias ações internas entre dois flushes podem produzir uma única versão. Regravações de bytes idênticos no mesmo caminho conservam uma versão. O tempo medido representa execução observada, com precisão de amostragem, e o histórico anterior permanece desconhecido.

Para um save de bateria, cores com serialização podem gerar um state acompanhante. A relação registra o atraso e compartilha a imagem. Cores sem serialização conservam o save, com carregamento pelo menu nativo do jogo. A retomada visual de bateria usa seu state acompanhante. O menu informa a indisponibilidade quando esse state falta.

RASTATE v1 é validado por estrutura, memória e terminador. Contêineres RZIP v1 passam por descompressão limitada, tamanho e checksum integral. Formatos legados específicos de core recebem classificação explícita de formato opaco. A aceitação de um state pelo jogo depende também da compatibilidade do core.

## Retomada e recuperação

1. Conferir conteúdo ativo, identidade, hash do core, hash da versão e espaço livre.
2. Solicitar e preservar um novo state do momento corrente.
3. Copiar a versão selecionada para um slot nativo temporário alto, depois da cópia de segurança.
4. Registrar a intenção e publicar sem sobrescrita, com hash verificado e sincronização em disco.
5. Solicitar `LOAD_STATE_SLOT` em pausa e aguardar callback nativo, ausência de erro e status posterior.
6. Solicitar `FRAMEADVANCE` para renderizar o primeiro quadro restaurado, ainda em pausa.
7. Retirar a captura e a lista, depois solicitar a retomada do jogo.
8. Limpar apenas a cópia derivada de carregamento sob assinatura e hash correspondentes.

Uma recusa tenta recuperar o momento anterior e informa o resultado. Uma solicitação nativa já enviada continua aguardando confirmação, pois a API não fornece cancelamento seguro. Após interrupção, a próxima sessão reconcilia cópias de carregamento registradas. Arquivos divergentes são preservados. Versões históricas permanecem disponíveis.

A publicação do payload antecede a transação do catálogo. Uma interrupção pode deixar um objeto sem referência, preservado para revisão. SQLite usa transações duráveis. Existe um lease por jogo/core. O arquivo de configuração e o diário pertencem à operação de sessão. O monitor limita payloads a 512 MiB, imagens a 16.777.216 pixels e exige reserva de 10 GiB além do trabalho estimado. A retenção do histórico é cumulativa e o tamanho de cada versão acompanha o core.

## Escopo de aceitação

A integração visual usa o roteador Linux/KDE existente. O caminho sem esse roteador registra o histórico e conserva o carregamento nativo do RetroArch. O backend contém tratamento de locks e publicação para Windows. Aceitação Windows, foco/composição na sessão física e gameplay com controles reais exigem ensaio no host correspondente.

O ensaio automatizado local usa RetroArch 1.22.2 instalado, core libretro próprio, conteúdo sintético, vídeo nulo e UI em Xvfb. O teste verifica bytes serializados, SRAM, thumbnail, retomada do contador original e primeiro frame posterior. As capturas do ensaio mostram a interface com conteúdo sintético. As matrizes locais de telas cobrem 16:10, 16:9, 4:3, 5:4, ultrawide e retrato.

## MAME no launcher Linux/KDE

Em jogos cujo driver declara suporte a states, **Select + Y** abre o histórico em pausa. **Y** grava a partir do jogo pausado, **A** restaura a versão selecionada e **B** fecha o histórico. O painel usa thumbnails do vídeo emulado. A retomada preserva o estado atual, valida a mídia e a versão, carrega o buffer nativo e deixa o MAME apresentar o primeiro quadro restaurado antes de devolver a entrada. A retomada usa a tela nativa em pausa enquanto a geometria dos layouts MAME carece de identificação.

Os buffers criados pelo histórico ficam em `emulator/data/MAME/states/journey/<game_id>/`. Slots `.sta` e gravações internas permanecem no fluxo nativo. A ponte Lua usa um diretório privado por sessão com ações fixas. O ensaio com o MAME 0.289 confirmou gravação, miniatura e retomada no Pong e em um cartucho sintético de NES com o vídeo nulo. O aceite com janela, controle físico e outros drivers continua pendente. [API Lua do MAME](https://docs.mamedev.org/luascript/ref-core.html)

## Outras integrações

### melonDS e Flycast

O launcher Linux pode selecionar builds com a ponte EmuAtlas do melonDS 1.1 e do Flycast 2.7. As fontes da ponte ficam em `tools/roms/native-save-bridges/`. `prepare.py` aplica a integração a um checkout isolado na revisão upstream fixada. A ponte troca comandos em um diretório privado da sessão e só confirma o histórico depois de identificar a mídia em execução. O launcher seleciona um build instalado quando o manifesto ao lado do binário confirma o protocolo e o SHA-256. O lançamento padrão continua disponível enquanto o manifesto estiver ausente.

| Runtime | Binário em `emulator/linux/` | Protocolo no `save-bridge.json` |
| --- | --- | --- |
| melonDS | `melonds/melonDS-save-bridge` | `melonDS-1.1-emuatlas-1` |
| Flycast | `flycast/flycast-save-bridge` | `Flycast-2.7-emuatlas-1` |

O histórico usa `emulator/data/MelonDS/states/journey/` ou `emulator/data/Flycast/states/journey/`. A retomada usa o quadro mostrado pelo próprio emulador. O painel lateral de controles fica oculto durante essas sessões porque a área de jogo depende do layout nativo. O melonDS captura as duas telas no renderizador de software e preserva o caminho do save de cartucho. O Flycast só disponibiliza a ponte quando a sessão aceita save states, com a interface de pausa nativa fechada, GGPO desativado e modo hardcore inativo. [melonDS 1.1](https://github.com/melonDS-emu/melonDS/blob/1.1/src/frontend/qt_sdl/EmuThread.cpp), [Flycast 2.7](https://github.com/flyinghead/flycast/blob/v2.7/core/ui/mainui.cpp)

O ensaio isolado do melonDS 1.1 no Steam Deck usou um cartucho sintético e confirmou estado estável em pausa, gravação SQLite com PNG 256×384, preservação do momento anterior ao carregamento e retomada. O build Linux usa Qt/XWayland no lançamento gerenciado. O teste com os botões físicos e a composição da janela continua pendente.

O ensaio do Flycast 2.7 no Steam Deck usou um jogo de Dreamcast em CHD, OpenGL e o caminho de entrada do menu com P1 simulado. Select + Y confirmou a pausa em 101 ms, duas capturas em pausa produziram o mesmo state, Y gravou o histórico SQLite com PNG 640×480 e A restaurou o state preservado antes de retomar. O teste com os botões físicos e a validação com Vulkan continuam pendentes.

### Integrações pendentes

- Dolphin tem pausa e save states na própria interface. A integração depende de confirmar os resultados no processo em execução. [Dolphin State](https://github.com/dolphin-emu/dolphin/blob/master/Source/Core/Core/State.h)
- PCSX2 aceita pedidos por slot via PINE, mas o retorno do protocolo confirma o envio à thread da VM, antes da conclusão do carregamento. A integração precisa da confirmação da VM. [PCSX2 PINE](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/PINE.cpp)
- DuckStation expõe a restauração e a atualização de vídeo ao código interno. Falta comprovar um canal externo com confirmação na versão instalada. [DuckStation System](https://github.com/stenzek/duckstation/blob/master/src/core/system.h)
- PPSSPP usa callbacks internos na conclusão de saves. O canal de controle para o launcher precisa expor essa confirmação. [PPSSPP SaveState](https://github.com/hrydgard/ppsspp/blob/master/Core/SaveState.cpp)

## Referências upstream do RetroArch

- RetroArch command interface e comandos de sessão. [Documentação oficial](https://docs.libretro.com/development/retroarch/network-control-interface/)
- Implementação de comandos na versão ensaiada. [command.c](https://github.com/libretro/RetroArch/blob/69a4f0ea1e/command.c)
- Serialização, tarefas de save/load e thumbnails. [task_save.c](https://github.com/libretro/RetroArch/blob/69a4f0ea1e/tasks/task_save.c)
- Contêiner de compressão lossless nativo. [rzip_stream.c](https://github.com/libretro/RetroArch/blob/69a4f0ea1e/libretro-common/streams/rzip_stream.c)
