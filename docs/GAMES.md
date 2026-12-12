# Jogos no OrdaX (sem barreiras, sem promessa falsa)

## O que já entra na imagem

- **Gamepad**: kernel `xpad` (Xbox, com rumble), `hid_playstation`,
  `hid_nintendo`, `hid_steam`, `hid_sony`, `hid_microsoft`, interface
  `joydev`, `uinput`/`uhid` (controle virtual/remap, estilo Steam Input)
  e `fuse` (AppImage/pressure-vessel). Módulos fail-soft no coldplug.
- **Vulkan/Mesa**: RADV (AMD) e lavapipe (software), `vulkan-loader`,
  SDL2 Wayland (com `SDL2_OPENGLES`, sem o qual o driver Wayland caía
  silenciosamente do `.config` resolvido — medido em 12/12/2026) e
  `libevdev` para jogo nativo. **ANV (Vulkan Intel) não entra**: no
  Buildroot 2026.08 pinado ele depende de toolchain glibc e o runtime
  é musl, então o símbolo era descartado em silêncio e a promessa
  anterior era falsa — em Intel, Vulkan é só lavapipe (software) e o
  caminho acelerado é OpenGL/iris. NVIDIA Vulkan (NVK) também não tem
  símbolo no pinado — NVIDIA segue OpenGL/nouveau. `vulkan-tools`
  (`vulkaninfo`/demos) saiu por ser só diagnóstico; o loader fica e
  `build.py` agora falha se qualquer símbolo de games cair do
  `.config` resolvido.
- **Captura gameplay**: screenshot pelo `grim` (MCP/UI) e gravação de tela
  contínua pelo `wf-recorder` **vendorizado** 0.6.0
  (`bootstrap/surface-runtime/external/package/ordax-wf-recorder/`,
  `BR2_PACKAGE_ORDAX_WF_RECORDER=y`, binário em required paths; uso em
  `owner_media_share.py`), além do encode GStreamer já presente
  (`pipewire` + plugins wayland/VA/VPX/Matroska). `obs`/`xdg-desktop-portal`
  não existem no Buildroot pinado e não são prometidos. Prova física da
  gravação continua pendente de hardware.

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
  (checkout/caminho/URL `.zip`/`.tar.gz`, `verified:false`, em
  `state/`) pela loja owner — nada bloqueia, mas glibc/32-bit precisa
  vir dentro do pacote do dono (ex.: pressure-vessel/Steam Runtime
  extraído), porque a imagem não fornece.
- Próximo passo real para Proton jogável: buildar o Wine WoW64 pinado
  contra o substrate musl (gate já documentado) ou um runtime glibc
  side-by-side em `state/`; até lá, jogo nativo Linux (SDL2/Vulkan) é o
  caminho suportado e gamepad/Vulkan/captura acima já servem a ele.

Prova física (gamepad pareado, `vulkaninfo`, FPS) continua pendente de
hardware; matriz marca `gamepad`/`vulkan` como `pending` e
`steam-proton-gaming` como não-reivindicado.
