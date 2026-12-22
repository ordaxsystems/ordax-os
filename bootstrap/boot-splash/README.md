# Boot pré-Surface OrdaX — vídeo e áudio originais

**Status: candidato de código, com os dois assets binários já no repositório (hashes travados abaixo, verificados no build); não homologado em pendrive real — a prova física segue pendente.** A PR pós-Surface #1586 foi encerrada sem merge. Esta implementação ocupa apenas a **Base Developer**, iniciando na transição do kernel para a Base, antes do Git e antes do compositor/Surface; não altera a marca UEFI/BIOS.

## Fonte e mídia travadas por hash

- Original do proprietário: `ordax-os-boot.mp4` (1280×720, 24 fps, 8,833 s, H.264 + áudio AAC original), SHA-256 `bcab385c001833529cd40b9bb8685e5eb33b7fec12b308d4a3a047965f500769`.
- Quadros já pré-decodificados: `media/frames.rgb565.zst` (RGB565 little endian, 1280×720, 24 fps, 212 quadros, ~20 MiB), SHA-256 `691247dc90a44ffcbeb6c3ae953f756b74f2fff5f0cd3e84f98de36c5747f2ab`.
- Áudio original extraído e preservado em PCM estéreo 48 kHz: `media/boot-audio.wav` (~1,7 MiB), SHA-256 `78c35e843facdf25033d207acd82f6ba4354cdd75763bca48494a86c36e9b1f0`.
- Fonte canônica dos hashes: `asset-lock.json`, verificada pelo builder; cópias com bytes divergentes **fazem falhar o build**.

Os dois binários vivem no repositório, em `bootstrap/boot-splash/media/` (`frames.rgb565.zst` e `boot-audio.wav`), e o builder confere o SHA-256 de cada um contra o `asset-lock.json` — cópia com bytes divergentes faz o build falhar. **Não codificar binário em scripts base64, não fazer runtime download, não commitar o MP4 em `system/surface/`.**

## Execução e handoff

`bootstrap/dev-base/ordax-dev-init` inicia o controlador opcional em segundo plano durante o boot normal. O renderizador C `fb_splash.c`, compilado estaticamente pelo builder musl do Developer, recebe os quadros via `zstd -dc` e desenha diretamente em `/dev/fb0`. Não há FFmpeg, navegador, HTTP, JavaScript ou decodificador de vídeo nessa fase. O PCM reproduz pela saída ALSA padrão com `aplay` somente quando o dispositivo de áudio existe.

A Base já dispõe do componente `zstd`; o perfil owner-development acrescenta `BR2_PACKAGE_ALSA_UTILS` e `BR2_PACKAGE_ALSA_UTILS_APLAY` (o staging reprova o build se `zstd` ou `aplay` faltarem no rootfs). O áudio do kernel permanece modular (`CONFIG_SND`, HDA e USB como `=m` no fragmento canônico — decisão do owner do kernel, sem variante por perfil); por isso o `ordax-dev-init` carrega `snd_hda_intel` e `snd_usb_audio` (fail-soft, com o teto de sempre) imediatamente antes de lançar o splash: o launcher testa `/dev/snd` uma única vez, no primeiro quadro, e drivers que chegam nos pontos posteriores de inicialização de hardware já são tarde demais. Outros codecs, DSPs modernos e firmware ainda dependem de comprovação no hardware alvo.

Ao assumir o dispositivo DRM, `system/surface/bin/ordax-surface` chama `ordax-boot-splash-stop` via FIFO local com timeout de 1 s para encerrar a animação e o áudio; isso impede dois renderizadores concorrentes e **não repete o vídeo na Surface**. Se a Surface iniciar antes dos 8,8 s, interrompe ambos; caso contrário, o último quadro permanece na tela até a próxima fase. A sequência não fica aguardando a animação terminar.

Em manutenção/erro/recovery, o init interrompe o splash e devolve o console. Sem framebuffer, DAC/ALSA, codec/firmware ou arquivo validado, o boot segue pelo console sem travar. O launcher registra em `/run/ordax-boot-splash.log` os marcadores `ORDAX_BOOT_SPLASH=started`, `ORDAX_BOOT_SPLASH=finished renderer_rc=<rc>`, `ORDAX_BOOT_SPLASH=skipped_missing_prerequisite` ou `ORDAX_BOOT_SPLASH=skipped_control_root` (falha ao preparar o diretório/FIFO de controle; além da linha `ORDAX_BOOT_AUDIO=…`), para o recibo da prova física distinguir splash executado, fallback e ausência de lançamento. Ressalva: interrupção por sinal (`INT`/`TERM`/`HUP`, ex.: handoff para a Surface) pode encerrar o launcher após `started` sem linha `finished` — nesse caso o recibo deve ler `started` sem `finished` como execução interrompida, não como ausência de lançamento. O som está no **escopo obrigatório do produto**, mas não é alegado como funcional em todos os notebooks antes de prova física.

## Gates

1. Assets binários no repositório com hashes exatos (asset-lock), sem incluir a fonte MP4 no runtime — satisfeito; a CI confere os hashes a cada build.
2. Validar compilação estática, tamanho do rootfs e Kconfig efetivo no CI do Creator Developer.
3. Validar início do splash antes do Git, erros/recovery e interrupção ao iniciar Cage/DRM. Teste automático de parser não substitui prova com /dev/fb0 real.
4. Validar som nos alto-falantes físicos do notebook, nível de volume aceitável, disponibilidade de ALSA e sincronização.
5. Exigir evidência do USB real, HDMI/eDP framebuffer e rollback da Base sem regressão antes de afirmar prontidão.
6. Isolar canal Developer; nenhum asset deste candidato libera assinatura ou instalação do Stable.
