# Local AI Runtime candidate — 2026-12-02

**Status:** CANDIDATE / NOT PROMOTABLE. Esta evidência registra uma build real e uma prova de execução em Linux para o commit exato `ef5d4cfa78c01a4224f81746b060a753b6e739ad`. Não é assinatura Stable canônica, publicação, ativação nem autorização de mídia física.

## Execução e retenção

- Repository: `ordaxsystems/ordax-os`.
- Workflow: [Local AI Runtime Candidate](https://github.com/ordaxsystems/ordax-os/actions/runs/46991289621).
- Job: `candidate`, concluído com sucesso em 02/12/2026.
- Source commit: `ef5d4cfa78c01a4224f81746b060a753b6e739ad`.
- Artifact de proveniência/recibos: ID `15664787422`, ZIP SHA-256 `ea519e2f1acb96e67225b405ae500572f1da3443a8aadefb8a1f3de04efff9f1`.
- Artifact operacional: ID `15665167002`, ZIP SHA-256 `aea2ad2152d87f89f5296a9135a77ae9edcdcf549cfe487d08c57a18eda3f612`.
- Ambos os artifacts expiram em 16/12/2026. O arquivo pequeno de recibos foi baixado e conferido; o artifact operacional grande foi identificado pela API, mas não foi baixado novamente nesta auditoria.

## Proveniência e reprodutibilidade

O runner `ubuntu-24.04` confirmou as seis versões exatas do toolchain Linux registradas em `system/services/local-ai/source-lock.json` (`LINUX_INFERENCE_TOOLCHAIN=PASS`). O builder foi executado duas vezes no mesmo commit; ambas as proveniências e árvores foram verificadas.

| Entrada | Identidade verificada |
|---|---|
| Engine | llama.cpp, commit `7ab4ee7baad2d920464cbacfad4f4b07cf111fd2`, ELF estático x86_64, 17.039.536 bytes |
| Engine SHA-256 | `c170393570f105856508d5d2f5423e853194dbcd8a55e61136f084e9a0619471` |
| Modelo | `Qwen3.5-0.8B-Q4_0.gguf`, revisão `9447f74`, licença Apache-2.0 |
| Modelo SHA-256 / tamanho | `57d1997790d1744fba5b40a7317df71ea5e2acee28c47e78f0cce39c0703f8cf` / 563.036.064 bytes |
| Runtime EROFS SHA-256 | `6fc19f2a61b67c104019681f15926c59e8b2a8d31b62ce065a9f286484f318e5` |
| Runtime EROFS tamanho | 568.061.952 bytes |
| Normalized tar SHA-256 | `bbf0de2dc6c0aa467591afaba1043d1f1ee769c54ea949913e0a6bf5fdc1ee0f` |
| Tree manifest SHA-256 | `78cb4d99c3973a9b154758c24b19887d1b1ff3cfa20ff2f92bd9d296441d36e1` |
| Source-lock SHA-256 | `dc988d00262268d392d4bb7bb7fc44a54ef3ca09c073a1fb7cbe74ae4fd25c46` |

Os dois builds produziram o mesmo SHA-256 do engine, normalized tar, tree manifest e imagem EROFS. A imagem contém o engine, o modelo, as duas licenças e a política runtime. Não requer download do modelo em runtime.

## Provas de execução

- EROFS montado read-only no runner.
- Modelo carregado e inferência real executada: 8 tokens gerados.
- Requisição sem autenticação negada; inferência autenticada aceita.
- Listener restrito a `127.0.0.1:17865`; sem listener wildcard.
- SSE autenticado: 11 eventos e 32 caracteres de texto.
- Desconexão do cliente observada; o backend permaneceu pronto depois da desconexão.
- Health final: `{"status":"ok"}`.

## Limites explicitamente não provados

- `LOCAL_AI_ENGINE_SERVER_SIDE_ABORT_PROVEN=NO`: desconectar o cliente não prova que o cálculo interno do engine foi interrompido.
- `LOCAL_AI_BUILDROOT_ABI_PROVEN=NO`: a build reproduzível ocorreu no toolchain Ubuntu fixado; a ABI do Buildroot ainda exige prova separada.
- A execução não prova desempenho no notebook/target físico, cold-health, boot físico, Secure Boot, assinatura Stable canônica ou recuperação física.
- `activation_performed=false`, `physical_artifact_authorized=false` e `physical_write_authorized=false`.

**Resultado:** build e inferência reais passaram para um candidato do commit exato. O candidato continua `candidate-not-promotable`; deve ser integrado à cadeia Portable v4 assinada e materializada e receber prova de ABI/hardware antes de qualquer promoção Stable.
