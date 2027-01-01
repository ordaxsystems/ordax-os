# Jogos no OrdaX (sem barreiras, sem promessa falsa)

> **Estado (14/12/2026):** a imagem de desenvolvimento carrega o
> runtime Surface **enxuto** — o userspace de jogos descrito abaixo
> (Vulkan/SDL/captura) **não** está nele. Ele está preservado,
> símbolo a símbolo, no perfil completo
> (`bootstrap/surface-runtime/configs/ordax_surface_full_defconfig.txt`)
> e volta como camada posterior sobre o runtime. O suporte de
> **kernel** a gamepad (primeiro item abaixo) permanece na imagem.

## O que entra — imagem enxuta vs. perfil completo/camada posterior

> Leitura: só os dois primeiros itens (gamepad de kernel e navegação por
> controle) estão inequivocamente na imagem enxuta atual, ainda com prova
> física pendente e sem gate rastreado no snapshot de issues auditado.
> Vulkan/Mesa/SDL são perfil completo/camada posterior. Não leia o título
> desta seção como "tudo abaixo já está na imagem enxuta".

- **Gamepad**: kernel `xpad` (Xbox, com rumble), `hid_playstation`,
  `hid_nintendo`, `hid_steam`, `hid_sony`, `hid_microsoft`, interface
  `joydev`, `uinput`/`uhid` (controle virtual/remap, estilo Steam Input),
  `hidp` (gamepad Bluetooth: sem ele o `btusb` sobe mas nenhum HID
  aparece) e `fuse` (AppImage/pressure-vessel). Módulos fail-soft no
  coldplug — inclusive `hid_sony`/`hid_microsoft`/`hidp`, que estavam
  no fragmento do kernel mas fora do arquivo de módulos/coldplug, ou
  seja, DualShock 4 e Xbox Bluetooth nunca carregavam.
  Dispositivo plugado depois do boot carrega o driver pelo uevent helper do
  kernel (`/sbin/ordax-hotplug`, modprobe do modalias), sem precisar reiniciar
  com ele conectado.
- **Navegação da Surface por controle**: o gamepad também comanda o
  shell (`system/surface/ui/gamepad-navigation.mjs`, Gamepad API,
  mapeamento padrão): direcional/analógico esquerdo move o foco
  (setas para os handlers existentes de menu/launcher, movimento
  espacial como fallback), A ativa, B volta (Escape), LB/RB cicla o
  foco. Ao conectar, o aparelho é nomeado numa live region localizada
  nos 5 locales do catálogo (cobertura de labels, não launch-complete; ver [LOCALIZATION](LOCALIZATION.md)). Sem Gamepad API no motor, o mount é inerte — nada é
  prometido. Prova física (parear e navegar no notebook) pendente.
- **Vulkan/Mesa** (perfil completo/camada posterior; fora do runtime
  enxuto): RADV (AMD) e lavapipe (software), `vulkan-loader`,
  SDL2 **e SDL3** com drivers Wayland, X11 (via Xwayland), KMSDRM e
  OpenGL/GLES (antes só SDL2 Wayland: jogo que força X11 e jogo moderno
  linkado em `libSDL3` não tinham driver/biblioteca) e `libevdev` para
  jogo nativo. Os payloads (`libSDL2`/`libSDL3`, `libvulkan`, drivers
  `libvulkan_radeon`/`libvulkan_lvp` e os ICD JSON em
  `usr/share/vulkan/icd.d/`) eram `required_runtime_paths` do perfil
  completo: sem ICD o loader não acha driver nenhum, e nada provava a
  presença deles. No runtime enxuto eles não são exigidos (o contrato
  de testes os fixa contra o perfil completo preservado).
  Limites do Buildroot pinado, medidos no `.mk`: SDL2/SDL3 compilam com
  Vulkan de vídeo **desligado** (`--disable-video-vulkan`/`SDL_VULKAN=OFF`),
  então `SDL_Vulkan_CreateSurface` não existe — Vulkan direto pelo
  loader/ICD funciona, superfície via SDL não; PulseAudio também é
  desligado no SDL (áudio SDL é ALSA) e HIDAPI joystick é desligado
  (gamepad SDL vai por evdev/libudev). **ANV (Vulkan Intel) não entra**: no
  Buildroot 2026.08 pinado ele depende de toolchain glibc e o runtime
  é musl, então o símbolo era descartado em silêncio e a promessa
  anterior era falsa — em Intel, Vulkan é só lavapipe (software) e o
  caminho acelerado é OpenGL/iris. NVIDIA Vulkan (NVK) também não tem
  símbolo no pinado — NVIDIA segue OpenGL/nouveau. `vulkan-tools`
  (`vulkaninfo`/demos) saiu por ser só diagnóstico; o loader fica e
  `build.py` agora falha se qualquer símbolo de games cair do
  `.config` resolvido.
- **Cache de shaders persistente**: `ordax-surface` exporta
  `MESA_SHADER_CACHE_DIR=/var/lib/ordax-user/.cache/mesa_shader_cache`
  (teto `MESA_SHADER_CACHE_MAX_SIZE=1G`, sobrescrevível pelo dono).
  Sem isso o cache Mesa seguia o `XDG_CACHE_HOME` em tmpfs por-SHA e
  todo boot recompilava todos os shaders Vulkan/OpenGL — travadas e
  carregamento lento a cada partida. Apagar essa pasta só custa uma
  recompilação; ela nunca guarda dado do dono.
- **Captura gameplay** (perfil completo/camada posterior — fora da imagem enxuta, ver Estado acima): screenshot pelo `grim` (MCP/UI) e gravação de tela
  contínua pelo `wf-recorder` **vendorizado** 0.6.0
  (`bootstrap/surface-runtime/external/package/ordax-wf-recorder/`,
  `BR2_PACKAGE_ORDAX_WF_RECORDER=y`, binário em required paths; uso em
  `owner_media_share.py`), além do encode GStreamer já presente
  (`pipewire` + plugins wayland/VA/VPX/Matroska). `obs`/`xdg-desktop-portal`
  não existem no Buildroot pinado e não são prometidos. Prova física da
  gravação continua pendente de hardware.

## Jogos feitos no Godot (perfil do dono)

Um jogo do Godot é um pacote `.pck`, igual em todos os sistemas, e um programa
que o toca. "Abrir" num `.pck`, em Arquivos, toca o pacote com o programa
oficial do Godot para Linux. O jogo é da pessoa: nenhum vem no OrdaX nem sai do
disco dela.

- **Por que não um Godot em musl:** os drivers do Mesa teriam de vir juntos, e o
  runtime enxuto não tem Vulkan. A imagem glibc dos programas do Windows
  (`bootstrap/windows-engine/`) já traz o Mesa mais novo, com OpenGL e Vulkan
  para Intel, AMD e NVIDIA (nouveau e NVK), e já fica no disco de quem a usa.
  Não há Godot compilado por nós para manter.
- **O que é baixado, só depois do sim:** essa imagem, se faltar; 30 MB do arquivo
  oficial de modelos de exportação do Godot (só os bytes do programa Linux); e a
  `libwayland-cursor` do Debian. `system/surface/runtime/godot-player.json` fixa
  os dois últimos pela impressão digital.
- **Onde roda:** `godot_launch.py` usa o quarto de Forge, Chrome e Windows
  (usuário comum, pacote só para leitura). O jogo vê a tela, o som, a rede, a
  placa e os controles que já estavam ligados; nunca o teclado de outra janela
  nem os arquivos da pessoa. O que ele salva fica em
  `state/ordax/games/home-…`, pelo nome do pacote: uma versão nova com o mesmo
  nome acha os jogos salvos.
- **Desenho:** vale o modo que o jogo pede. Sem placa com Vulkan bom, ou depois
  de uma falha com Vulkan naquele pacote, ele abre em OpenGL.
- **Escolhas da pessoa:** um `jogo.cfg` ao lado de `jogo.pck`, no formato do
  `override.cfg` do Godot, por exemplo
  `[rendering]` e `renderer/rendering_method="forward_plus"`.
- **Medida:** `state/ordax/games/game.log` diz o driver e a placa em uso e, uma
  vez por segundo, os quadros por segundo.
- **Prova:** `.github/workflows/godot-games.yml` baixa o que está fixado, como o
  computador faz, e toca um jogo pequeno nosso em OpenGL e em Vulkan, com som,
  **no processador**. Velocidade e placa real não são provadas por ela.

Limites: só pacotes do Godot fixado (hoje 4.8); não abre jogo em C# nem com
extensão nativa; um jogo por vez; controle ligado depois de abrir não aparece;
Alt+F4 encerra na hora, sem o jogo salvar. O compositor ainda não prende o
mouse na janela: em jogo que gira a câmera com o mouse, use tela cheia (F11).

**Placa NVIDIA:** só Kepler e a primeira Maxwell (GTX 600, 700, 745 e 750) saem do
relógio mínimo com o driver aberto; é o que `ordax-dev-init` pede. Mesmo assim,
espere menos do que com o driver da NVIDIA, e meça antes de prometer. O driver
da NVIDIA não entra: o módulo dele é fechado nessas placas e a série 580 é a
última que as atende.

## Steam / Wine / Proton — caminho honesto

Steam é userspace proprietário **glibc + 32-bit**; o runtime OrdaX é
**musl x86_64 sem package manager**. Portanto Steam/Proton **não são
assados na imagem** e nenhum símbolo inventado finge isso:

- O Wine do Buildroot pinado só builda para alvo **i386**
  (`depends on BR2_i386`) — inutilizável neste runtime.
- O candidato canônico é o Wine 11.0 WoW64 pinado em
  `bootstrap/windows-compat-runtime/` (existe na árvore: `source.json` +
  probe) — **fonte pinada, ainda não buildado nem ativável** (ver `docs/WINDOWS-COMPAT-RUNTIME.md`).
- Caminho do dono hoje: instalar o runtime de jogo como **app local**
  (checkout/caminho/URL `.zip`/`.tar.gz`/`.tar.xz`/`.tar.bz2`,
  `verified:false`, em `state/`) pela loja owner — os formatos reais de
  Wine/Steam/Proton (xz/bzip2, com hardlinks internos materializados
  como cópia) instalam; nada bloqueia, mas glibc/32-bit precisa
  vir dentro do pacote do dono (ex.: pressure-vessel/Steam Runtime
  extraído), porque a imagem não fornece.
- Próximo passo real para Proton jogável: buildar o Wine WoW64 pinado
  contra o substrate musl (gate já documentado) ou um runtime glibc
  side-by-side em `state/`; até lá, jogo nativo Linux (SDL2/Vulkan) é o
  caminho suportado e gamepad/Vulkan/captura acima já servem a ele.

Prova física (gamepad pareado, `vulkaninfo`, FPS) continua pendente de
hardware; matriz marca `gamepad`/`vulkan` como `pending` e
`steam-proton-gaming` como não-reivindicado.
