# Manifesto de Inteligência de Apps

Status: **contrato público v1** (revisado 2026-12-21) · canal: produto

Auditoria documental: não prova: execução de ferramentas nem autoridade do app (`authority=none`, `toolExecution=false`).

O `ordax.app-intelligence-manifest/1` define como um app descreve ao OrdaX Intelligence o que ele é, como deve ser interpretado e quais intenções de alto nível oferece.

## Objetivo

O manifesto permite que o OrdaX Intelligence descubra semanticamente um app instalado sem depender do conhecimento congelado do modelo local.

Ele é a fonte operacional atual para:

- instruções específicas do app;
- intenções que o usuário pode expressar por texto ou voz;
- parâmetros esperados;
- classificação do efeito da intenção;
- política de confirmação.

O treinamento do modelo pode ajudar no conhecimento geral, mas não substitui esse contrato.

## Limite de autoridade

O manifesto é **declarativo e não autoritativo**:

```text
execution = declarative-only
authority = none
```

Um app não ganha permissão para executar ações porque declarou uma intenção. A execução futura precisa ser ligada por um contrato público de runtime, passar pelas permissões do OrdaX e respeitar confirmação/política.

`ordax.intelligence/1` continua consultativo e com `toolExecution=false`.

## Apps oficiais

Todo app first-party distribuível deve possuir:

```text
apps/<app-id>/
  app.json
  ai/
    manifest.json
  src/
  assets/
  tests/
```

O `appId` e o `appVersion` do manifesto devem corresponder ao `app.json`.

Intents precisam ser namespaced pelo app:

```text
notes.create-note
studio.open-project
commerce.publish-product
```

## Padrão de reconhecimento para todos os apps oficiais

Este manifesto é **obrigatório para cada app first-party distribuível** e é
validado contra `app.json`. A verificação de cumprimento roda no owner
`ordax-apps` (`tools/verify_app_intelligence.py` de lá), não neste repo;
este documento define o contrato, não prova o cumprimento. O mínimo é a
**mesma estrutura pública de
identidade, versão, instruções e lista de intents** em todos os apps; não
exigir que apps diferentes implementem as mesmas funções. A lista `intents`
pode estar vazia quando nenhuma intenção for comprovada. Para ações
semânticas, `actions/manifest.json` segue o contrato já existente e
referencia somente intents reais; não concede execução. O App SDK pinado,
compatibilidade, provider e lifecycle continuam nos respectivos SSOTs.

Uma nova intenção, por exemplo `exemplo.az`, pode ser validada sem
alterar o OS desde que use os campos/efeitos/parâmetros aceitos por
`ordax.app-intelligence-manifest/1`. O Fabric projeta apenas Action
capabilities realmente declaradas e verificadas do slot `CURRENT` e
não precisa de um case especial para cada ID. Um novo **tipo de contrato**
(ao contrário de uma nova instância de intent) exige versão/migração
explícita; um novo efeito executável exige suporte do provider,
consentimento e política. A publicação como ferramenta MCP é **separada**:
Runtime e Platform não recebem authority pelo manifesto.

Veja [guia canônico do Capability Fabric](CAPABILITY-FABRIC.md)
para owners, revogação, evolução e exemplos de conexão. O owner do app
não deve criar `fabric.json` ou duplicar a Store.

## Apps externos

Instagram, Shopee, Photoshop e outros produtos externos não precisam implementar um arquivo do OrdaX.

O conector/adapter OrdaX correspondente é responsável por expor uma descrição compatível com este contrato. Assim, o modelo local usa o mesmo modelo mental para apps first-party e integrações externas, sem tratar software de terceiros como trusted first-party.

## Voz

Exemplo futuro:

```text
"ORDAX, publique o Homem de Ferro por 200 reais."
        ↓
speech-to-text
        ↓
OrdaX Intelligence
        ↓
intent: commerce.publish-product
parameters:
  product = "Homem de Ferro"
  price = 200
        ↓
runtime binding autorizado
        ↓
permission/confirmation gate
        ↓
execução
```

A etapa de runtime binding não faz parte deste manifesto v1.

## Efeitos

Os efeitos permitidos são:

- `none`: orientação sem leitura/escrita;
- `read`: leitura de dados;
- `write`: alteração interna do app;
- `external-write`: alteração em serviço externo;
- `destructive`: ação destrutiva.

`external-write` e `destructive` não podem declarar `confirmation=none`.

## Desempenho e caminho quente

Conhecimento operacional de apps é infraestrutura local de baixa latência. A resposta a um comando do usuário **não pode** depender de varrer repositórios, reler todos os manifests, consultar GitHub/Store ou reconstruir o catálogo semântico.

A composição confiável deve:

- validar manifests quando o app/pacote entra, muda de versão ou troca de revisão;
- compilar a projeção semântica uma vez por snapshot do catálogo;
- manter índices locais por `appId` e referências exatas;
- reutilizar objetos/contextos imutáveis enquanto a identidade do snapshot não mudar;
- invalidar somente a entrada cujo `appVersion`, revisão, source commit ou payload verificado mudou;
- atualizar catálogos fora do caminho quente de inferência sempre que possível;
- falhar de forma explícita e local se uma capability ainda não estiver pronta, sem bloquear a interface por minutos.

Consequentemente, uma interação normal segue:

```text
fala/texto
   ↓
índice local já validado
   ↓
contexto semântico pré-compilado
   ↓
Intelligence / modelo
   ↓
binding + permission gate separado
```

Não faz parte do caminho normal:

```text
prompt → scan de disco/repositório → rede → parse de todos os apps → modelo
```

Esse requisito vale tanto para a IA local/Intelligence quanto para clientes externos autorizados, incluindo o ORDAX Studio/MCP.

## Segurança

Instruções do app ficam abaixo das políticas do sistema e do usuário. Um manifesto nunca pode:

- elevar privilégios;
- ignorar confirmação;
- conceder acesso a arquivos, rede ou contas;
- substituir regras do OrdaX Intelligence;
- transformar texto do app em autoridade.

A instalação/assinatura do app e a autorização de uma ação continuam sendo decisões separadas.


## Consumo pelo Application Awareness

O serviço `system/services/intelligence/application-awareness.mjs` é o consumidor semântico do manifesto.

A composição confiável pode fornecer ao serviço apenas manifests first-party provenientes de um pacote já verificado. O serviço:

- revalida `appId` e `appVersion` contra a identidade first-party conhecida;
- rejeita manifests órfãos, duplicados ou associados a apps externos;
- projeta instruções e intents para o contexto consultivo do Intelligence;
- não expõe método de execução;
- mantém `actionExecutionAuthorized=false`, `modelToolExecutionAuthorized=false` e `toolExecution=false`.

Isso separa duas responsabilidades:

```text
pacote verificado
    ↓
application-awareness
    ↓
contexto semântico consultivo
    ↓
OrdaX Intelligence

execução
    ↓
contrato/binding separado
    ↓
permission + confirmation gates
```

A leitura física de `ai/manifest.json` do slot instalado pertence à composição/runtime confiável e não ao modelo, ao Studio ou ao próprio app.
