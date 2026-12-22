# Local AI performance qualification

Status: **ENGINEERING FOUNDATION — NOT A RELEASE GATE** (revised 2026-12-21) · channel: engineering

This document defines how OrdaX measures and later tunes the local inference
backend without weakening the target `stable-mvp` profile's portability,
privacy or signed-runtime boundaries.

## Current baseline

The target local AI artifact for the `stable-mvp` profile is byte-pinned and
uses the generic reproducible
`llama.cpp` build/launcher defined by the release lane. Performance flags must
not be changed opportunistically in the product runtime because changing the
engine or launcher changes the signed v4 payload identity. No signed Stable
image exists yet: `system/services/local-ai/source-lock.json` still records
`signed_release_artifact_required=true`, so "signed" here describes the
target identity, not a delivered release artifact.

Four engineering tools are available on the source tree and do **not** modify
the runtime artifact:

```text
tools/local-ai-hardware-probe/probe.py
tools/local-ai-benchmark/benchmark.py
tools/local-ai-baseline/report.py
tools/local-ai-baseline/compare.py
```

All four are covered by the `Intelligence Foundation` source gate.

## CPU contention policy in the Native system (source)

Both Stable and Owner/Development launch the **same** verified Local AI
backend through `system/services/local-ai/run-low-priority.sh`. The helper
uses POSIX `nice -n 10` if available and execs the original command
unchanged otherwise. This is a kernel CPU-scheduling hint to avoid stealing
Surface CPU time on small devices; it does not change the model/engine
artifact, model responses, signature, available RAM or inference readiness.
The helper runs only with the Local AI subprocess, never the Surface, Base,
updates or recovery. No new long-lived daemon or polling loop is introduced.

**Not yet proven for weak hardware:** peak RSS, mmap/page-cache impact,
first-token latency, throughput, context size, model quality and steady-state
swap pressure. Do not advertise a memory limit, lazy loading, benchmark win
or device compatibility minimum without physical measurements. The pinned
launcher in `local-ai-runtime.erofs` is intentionally unmodified: any future
engine/thread/context tuning must produce a new reproducible, signed artifact
with fresh performance qualification and rollback evidence.

## 1. Hardware capability probe

For engineering qualification, run:

```bash
python tools/local-ai-hardware-probe/probe.py
```

The engineering probe reads bounded `/proc/cpuinfo` and `/proc/meminfo` inputs
without shelling out. It reports normalized architecture, logical CPU count,
total/available memory, a bounded allow-list of common CPU features, and objective
compatibility with the currently pinned `linux-x86_64` engine artifact.

The probe deliberately does **not** invent RAM/CPU performance minimums and does
not output tuning flags. Today the only start blocker it may derive is an
architecture mismatch with the pinned engine artifact. Any future memory or
feature threshold must be justified by measured product behavior and added to an
explicit contract.

### Production pre-start probe

The MVP `hardware_probe_before_start` requirement is wired in
`bootstrap/stable-base/ordax-stable-init`. Stable Base remains minimal and does
not gain Python as a runtime dependency: the production pre-start probe is
POSIX/BusyBox-compatible shell and runs immediately before `ordax-local-ai` is
started.

The production probe intentionally enforces only the blocker already justified by
the contract: the pinned `linux-x86_64` runtime must execute on a compatible
architecture. Logical CPU count and total memory are emitted only as local boot
observability; they are not thresholds and cannot independently reject the
backend. A probe failure or architecture mismatch degrades Local AI through the
existing fail-soft path and still allows `/system/entrypoint` to continue.

The richer Python probe remains the engineering/benchmark input because it can
record bounded SIMD capability data without forcing that tooling into Stable
Base. The two roles are therefore deliberate rather than duplicated runtime
implementations: production decides only whether the pinned artifact can start;
engineering captures evidence used to evaluate later tuning.

## 2. Steady-state benchmark

With the pinned Local AI backend and its Native Host already running on
loopback (the benchmark defaults to the authenticated product-facing gateway):

```bash
python tools/local-ai-benchmark/benchmark.py \
  --expected-model qwen3.5-0.8b-q4_0 \
  --runs 5 \
  --n-predict 32 \
  --output local-ai-benchmark.json
```

The benchmark accepts only literal IPv4 loopback HTTP with an explicit port.
Its canonical default is
`http://127.0.0.1:8765/__ordax/native/local-ai` (the Native Host gateway).
The gateway attaches the ephemeral backend bearer credential; the benchmark
does not read, print or persist the secret. The raw `127.0.0.1:17865` engine
port is reserved for explicit **unprotected engineering runs**; a backend for
the target `stable-mvp` profile secured with `LLAMA_ARG_API_KEY_FILE` must reject unauthenticated
requests on that port. No automatic retry or fallback from Native Host to
the raw listener is permitted.

The tool discovers exactly one active model through `/v1/models`, fails
closed on model identity drift, performs one unreported warmup, and measures
bounded samples through `/v1/chat/completions` using precisely the schema
accepted by the Native bridge (model, user messages, token cap, stream=false;
no tools, stream or arbitrary sampling fields). Each request binds the
discovered canonical model ID. `tools/local-ai-baseline/report.py` inherits
the benchmark's default endpoint instead of maintaining a second URL.

The result records engine/model identity, API path, measured run count, token
budget, per-run wall latency, `usage.completion_tokens`, wall-clock tokens/second,
llama.cpp-reported predicted tokens/second when available, and medians.

A malformed chat response, invalid token count, ambiguous model discovery or
model-ID mismatch invalidates the benchmark instead of producing a partial result.
CI validates behavior with a fake loopback server; CI speed is never a product
performance threshold.

## 3. Composed target baseline

For a real notebook or USB target:

```bash
python tools/local-ai-baseline/report.py \
  --expected-model qwen3.5-0.8b-q4_0 \
  --runs 5 \
  --n-predict 32 \
  --output local-ai-baseline.json
```

The reporter composes the canonical hardware probe and benchmark. It requires
compatible hardware before inference and preserves both original schema payloads.
It rejects a benchmark measured through any path other than
`/v1/chat/completions`, so an older raw `/completion` measurement cannot be mixed
with the product-path baseline.

The report contains capability classes and performance metrics but no hostname,
account, prompt history, model responses, user files, tokens or remote telemetry
identity.

## 4. A/B baseline comparison

After measuring one controlled candidate on the same target:

```bash
python tools/local-ai-baseline/compare.py \
  local-ai-baseline.json \
  local-ai-candidate.json \
  --output local-ai-comparison.json
```

The comparator fails closed unless both baselines use the same engine/model ID,
product API path, run count, token budget and hardware fingerprint (runtime
platform, architecture, logical CPU count, total memory and common CPU-feature
set). Available memory is deliberately excluded from the fingerprint because it
is transient runtime state.

The output reports objective percentage deltas only:

- `latency`: negative means lower latency;
- `wall_tokens_per_second`: positive means higher wall throughput;
- `server_tokens_per_second`: positive means higher server-reported throughput,
  when both baselines expose it.

The comparator does **not** select a winner, apply a performance threshold, mutate
runtime bytes or promote a release. Product acceptance remains a separate human
and release-policy decision based on measured evidence.

## 5. Physical runtime correlation

The shared physical Surface probe now also aggregates the `local-ai` process
role. This means one physical session can correlate:

- Local AI CPU time and RSS growth;
- system-wide CPU busy and I/O wait ratios;
- Linux PSI for CPU, memory and I/O;
- physical block-device read/write deltas;
- Surface/native-host/chromium resource use.

The probe emits only aggregate counters. It does not expose the Local AI command
line, model path, prompt, response or user content.

This is the preferred evidence for deciding whether a future tuning candidate
actually improves the portable product instead of merely increasing raw model
throughput while making the rest of the OS less responsive.

## 6. Tuning workflow

For a real notebook/hardware target:

1. capture the untouched signed/pinned baseline;
2. keep model, prompt, token budget, API path and run count fixed;
3. change one engine/launcher variable at a time;
4. capture a candidate baseline on the same target;
5. compare with `compare.py` and inspect objective deltas;
6. reject candidates that break identity, loopback-only operation or bounded
   runtime contracts;
7. only after a measured candidate is deliberately selected, update the release
   lane and regenerate exact runtime hashes and signed v4 evidence.

CPU feature presence is an input to experimentation, not proof that a build or
threading policy is faster or sufficiently portable.

## 7. What remains

- complete the current CI/QEMU proof of the newly wired production pre-start
  hardware probe;
- collect the first baseline on the actual target notebook/USB environment;
- collect a simultaneous physical Surface performance probe with Local AI active;
- determine whether the portable generic engine meets the UX target;
- if not, evaluate controlled alternatives without changing the stable
  `ordax.local-ai/1` / `ordax.intelligence/1` APIs;
- if a tuned engine/launcher is adopted, re-pin and re-prove the whole Local AI
  runtime through the canonical release lane.

No cloud provider, tool execution, agent authority or prompt telemetry is enabled
by this performance workflow.


## Store de modelos e compatibilidade do dispositivo

A Loja possui uma seção **Modelos de IA** distinta de Apps. No MVP,
ela apresenta a identidade do modelo local previsto na distribuição,
o motor, a licença e o formato **sem** afirmar instalação ou atualização
independente. `tools/local-ai-model-catalog/render.py` produz uma projeção
`model-candidate.generated.mjs` verificável, exclusivamente a partir do
`system/services/local-ai/source-lock.json` canônico. O CI reprova divergência.
Essa projeção não é um novo catálogo de publicação, não transporta URLs,
não concede permissões e não aciona downloads.

A verificação de dispositivo reutiliza as portas existentes:

- `ordax.hardware-inventory/1`: arquitetura real coletada pelo Host;
- `ordax.system-metrics/1`: RAM total/disponível e espaço livre de usuário.

A avaliação é **conservadora**: x86_64 satisfaz apenas a exigência da arquitetura
do artefato ELF atual; ARM é incompatível; leitura ausente é desconhecida.
Sem medições qualificadas, **não** se atribuem RAM mínima/recomendada, desempenho
garantido nem aptidão para instalação. Os bytes fixados do modelo e do executável
são um **limite inferior**, não o tamanho final do pacote assinado.
O volume de armazenamento do usuário não precisa coincidir com o volume de
componentes, portanto não é usado como permissão de instalação. GPU é opcional
para a configuração CPU genérica inicial, não uma promessa de aceleração.

A Loja pode consultar novamente as informações sob pedido do usuário,
sem pesquisar rede, sem coletar arquivos pessoais e sem atrasar o boot.
Quando o canal de modelos independente estiver implementado com artefatos
assinados, compatibilidade por modelo e rollback, o estado exibido poderá
ser promovido por **prova de runtime e de lifecycle**, não por um botão visual.

Mínimos de RAM, espaço no volume real, requisitos de instruções e metas de
latência devem nascer de provas físicas versionadas em diferentes faixas
de hardware. Não publicar "compatível" só porque a arquitetura coincide.

### Ajustes → Inteligência e origem dos estados

A seção de Ajustes consome diretamente `ordax.local-ai/1` da composição
Native e mostra `ready/busy/stopped/error/unavailable` **observados**.
Quando não existe modelo ativo, não converte a identidade fixada do release
em prova de execução. A ficha planejada vem do mesmo
`model-candidate.generated.mjs` da Loja, sem segundo registro de modelos.
Não há preferência de modelo arbitrária nem download/instalação nessa seção.

O botão **Ver modelos de IA na Loja** utiliza
`ordax.app-activation/1` com `{appId:"store",target:"models"}`.
O Store existente consome esse destino como navegação, sem invocar lifecycle
de Apps nem introduzir permissões de execução. A composição local compartilha
a mesma instância de runtime e a inscrição de estado é encerrada junto à
Surface. A futura preferência de modelo ativo só deve existir depois de
integrar o canal assinado, rollback e a verificação real de compatibilidade.
