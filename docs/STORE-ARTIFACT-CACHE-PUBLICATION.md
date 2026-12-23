# Publicação do cache Native de artefatos da Loja

Status: **mecanismo de cache content-addressed; sem autoridade de assinatura, permissão ou ativação**

Revisado em 2026-12-21 (auditoria documental). Não prova: inventário combinado bundled+slot, instalação/atualização/desinstalação na Loja, nem confiança do artefato.

Owner: `system/surface/runtime/native_app_artifact_store.py`

O cache de artefatos é **content-addressed**, derivado exclusivamente de
identidades já validadas no plano do lifecycle. Este módulo não recebe URLs
ou seletores de versão, não verifica assinatura, não concede permissões e não
ativa apps. Assinatura, compatibilidade e ativação continuam em seus owners.

## Persistência sem substituição

Após validar SHA-256 e tamanho, os bytes são gravados em staging privado
no mesmo diretório de destino, sincronizados e marcados `0400`. O nome do
staging carrega o pid do processo publicador
(`.artifact-<pid>-*`): sucesso e falha tratada retiram o staging em
processo, e uma queda (crash/corte de energia) entre a criação e a
publicação é recuperada pela próxima operação de escrita/aquisição, que
remove somente o staging cujo pid dono não existe mais
(`reap_interrupted_artifact_staging`). Staging de pid vivo e staging
legado sem pid no nome nunca são removidos — são indistinguíveis de uma
publicação em voo em outro processo.
A publicação usa **`os.link(staging, destino)`** para criar o nome
definitivo de forma atômica e **não substitutiva**. Em sucesso, o nome de
staging é retirado e o diretório é sincronizado; somente então o arquivo
é reaberto e validado como arquivo regular, privado, com um único hardlink,
bytes e SHA-256 corretos.

O lock por digest coordena publicadores cooperativos, mas não justifica
`os.replace()`: um escritor concorrente que não segue esse lock poderia
criar um arquivo/symlink depois da checagem inicial. Nessa condição,
`os.link` falha com destino existente, sem tocá-lo; o staging da tentativa
é limpo e a operação **falha fechada**. Não apagar um destino que não
pertence a esta publicação. Uma falha de `fsync` também não declara
sucesso. A recuperação usa as verificações canônicas de cache.

Este mecanismo requer filesystem local com hardlinks; sem suporte,
a publicação **não** deve fazer fallback para `os.replace`/cópia
não atômica. Não criar outro CAS nem mecanismo paralelo de trust.

## Transporte Desktop (Windows) do mesmo protocolo

O adapter `system/adapters/desktop/store-artifact-transport.mjs` publica no
mesmo formato content-addressed, com staging `.store-artifact-*.tmp` no
diretório do digest e commit por hardlink não substitutivo. Sucesso e falha
tratada retiram o staging em processo; uma queda (crash/corte de energia)
entre a escrita do staging e o commit o deixaria no disco para sempre, pois
ele nunca é uma entrada válida de cache. Por isso cada aquisição começa
recolhendo o staging interrompido (`reapInterruptedArtifactStaging`): só
arquivos regulares com esse nome e mais velhos que a janela máxima de
publicação (escrita + fsync + link de até 32 MiB) são removidos — o staging
de uma publicação em voo é sempre mais novo e nunca é tocado.

## Provas

`tests/test_native_app_artifact_store.py` cobre publicação íntegra
com `st_nlink == 1`, reutilização válida, corrupção, permissões, symlinks
e a corrida na qual outro escritor cria arquivo regular ou symlink
imediatamente antes da publicação. A suíte é executada pelo workflow
`area-tests.yml` (area: runtime-component-candidate), que controla este mesmo owner.
`tests/test_desktop_store_artifact_transport.mjs` cobre o transporte
Desktop: aquisição a partir do cache sem rede e a coleta do staging
interrompido (velho removido, staging em voo e artefato íntegro preservados).
