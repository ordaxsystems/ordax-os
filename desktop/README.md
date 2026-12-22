# OrdaX Desktop — módulo Windows

**Código e publicação:** ordaxsystems/ordax-os/main, diretório desktop/.
Desktop, Surface e composição Native usam o mesmo SHA de fonte.
Não há outro host Windows ou repositório externo necessário ao desenvolvimento.

## Desenvolvimento direto (DEV)
Na raiz do OS: primeiro npm ci; depois npm ci --prefix desktop;
para executar a shell, node desktop/local-dev.cjs.
A visual Native vem de system/composition/native e system/surface/,
sem clone de ordax-surface nem instalação de outro Desktop.

Testes: node --test desktop/host-startup.test.cjs desktop/runtime.test.cjs.
A produção NSIS permanece no workflow existente
.github/workflows/windows-desktop-dev.yml, executado apenas quando necessário
com prova do mesmo OS SHA. O corte físico Windows foi comprovado pelo
workflow #44980537772 e pela instalação real com Surface Native pronta.
Mudanças de código do shell Electron exigem um novo NSIS validado; o conteúdo
Native/Surface DEV é atualizado pelo Git, sem reinstalar o shell por rotina.
Alterações exclusivas de Site e documentação não devem recompilar Native.

Auditoria de corte e evidências físicas: [docs/CUTOVER-2026-11-21.md](docs/CUTOVER-2026-11-21.md).
Essa prova é de build/snapshot anterior: não vale, sozinha, como recibo do
candidato atual nem como jornada de usuário fechada (ver abaixo).

## Estado da jornada do usuário (canal desktop-windows)

Leitura honesta da jornada baixar → instalar → abrir → usar → atualizar →
desinstalar, para não confundir código presente com produto entregue:

- **Sem download público hoje:** sem release autorizada, o catálogo público
  permanece vazio por desenho e a UI não inventa download
  (`docs/PUBLIC-SITE.md`). O pacote existente é Dev **unsigned** — alerta de
  editor desconhecido/SmartScreen é esperado; assinatura de release segue
  pendente. Ou seja: a jornada atual é do dono/Dev, não do público.
- **Loja abre sem catálogo real:** o endpoint falha fechado
  (`state:"unavailable"`, entradas vazias) enquanto envelope publicado,
  flags de publicação e origin de produção não forem ligados. Catálogo
  `ready`, quando existir, ainda não prova instalar/abrir/atualizar/remover
  um app real — esse ciclo precisa de recibo próprio.
- **Sistema parcialmente sem owner Windows:** rede é só presença WLAN
  read-only (sem scan/associação gerenciados); teclado e áudio não têm
  owner Windows (indisponível declarado, nunca sucesso simulado).
- **Não provado no candidato atual** (código presente, sem recibo E2E
  recente): sessão autorizada e negação a processo localhost, uso básico
  (arquivos/navegador), Aura respondendo offline por inferência real
  (`/health` 200 não prova inferência), Spaces pela UX autenticada,
  fechar/reabrir sem processo órfão, update preservando dados/modelo e
  recovery.
- **Desinstalação deixa resíduo de perfil por configuração atual**
  (`deleteAppDataOnUninstall:false`, `perMachine:false` em `package.json`):
  esperado no Dev; se é intencional para release é decisão do dono,
  ainda não tomada — esta documentação não a decide.

Pendências que dependem de decisão/prova do dono (não decididas aqui):
autorizar sessão física com candidato identificado (instalador, origem,
SHA-256, commit); escopo de rede/teclado/áudio (entregar ou fora de
escopo declarado); publicar envelope da Loja e ligar flags/origin;
declarar se o ciclo completo de app real entra neste fechamento; resíduo
na desinstalação; e quando autorizar release assinada/download público.
