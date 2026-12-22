# Novidades do OrdaX — em preparação

> **Estado deste documento: rascunho interno, ainda não publicado.**
> Ele registra, em linguagem de usuário, mudanças preparadas e revisadas
> no código. Publicar esta página (no site, neste repositório público ou
> em outro canal), e com qual versão/data/canal, é decisão pendente do
> dono — recomendação registrada: só publicar junto da primeira
> publicação real, para não criar uma página pública prometendo o que
> ainda não saiu. Enquanto isso, nada aqui é anúncio de lançamento.

*Atualizado em 21 de dezembro de 2026. O OrdaX ainda está em
desenvolvimento: nada do que está nesta página foi publicado, não há
uma versão nova para baixar e nenhuma data está prometida. É um
registro honesto do que foi preparado e revisado até aqui — quando
algo for lançado de verdade, esta página vai dizer o quê, quando e
para quem.*

## Sua conta, mais protegida

- **Avisos de entrar e criar conta traduzidos.** As mensagens que
  aparecem ao entrar ou criar sua Conta OrdaX foram preparadas em
  português e inglês, para você não esbarrar num aviso sem tradução
  justamente na hora de se identificar.
- **Erros explicados do jeito certo.** Quando alguma informação
  enviada está inválida, o sistema passa a responder "isso não está
  certo" em vez de um erro genérico de servidor — a diferença entre
  "confira o que você digitou" e "algo quebrou".
- **Permissão nunca aprovada no escuro.** Se algo der errado ao exibir
  os detalhes de um pedido de permissão, o botão de aprovar fica
  bloqueado em vez de liberado. Na dúvida, o OrdaX não aprova por você.
- **Regra de criação de Space consistente.** A forma de criar um novo
  Space (seu ambiente de trabalho com dados próprios) foi alinhada
  entre a documentação e o sistema, para o comportamento ser um só.

## Site e idioma

- **Página de demonstração mais segura.** A área interativa do site
  foi reforçada para que conteúdo digitado nela não vire código
  executado na página de outra pessoa.
- **Catálogo de versões mais confiável.** As informações que o site
  mostra sobre versões passaram por checagens de consistência, para
  não exibir um estado que contradiz outro.

## No computador (Desktop)

- **Tela inicial mais acessível.** A tela de abertura ganhou título,
  idioma declarado e estrutura reconhecível por leitores de tela.
- **Menus Editar e Exibir.** O aplicativo de computador ganhou os
  menus que você já espera encontrar em qualquer programa.

## Inicialização e pendrive (bastidores)

- **Proteção contra apagar a pasta errada.** As ferramentas que
  preparam a inicialização do sistema ganharam uma trava: elas se
  recusam a apagar pastas que não sejam as de trabalho delas.
- **Falhas registradas, não escondidas.** Quando a tela de abertura
  encontra um problema, ela passa a deixar registro do que aconteceu,
  em vez de falhar em silêncio — isso encurta o caminho até a correção.

## Segurança por dentro (bastidores)

- **Vigilância automática contra vazamento de senhas e chaves** no
  código do projeto, para que um segredo nunca seja publicado por
  descuido.
- **Conexões e verificações mais rigorosas** entre os serviços do
  OrdaX: endereços seguros obrigatórios, pedidos sem a comprovação
  esperada recusados, e informações sensíveis fora dos registros
  internos (logs).

## Documentação e qualidade (bastidores)

- **Documentação corrigida e mais honesta.** Dezenas de páginas foram
  revisadas para dizer exatamente o que já existe, o que está em
  preparação e o que ainda é plano — sem anunciar como pronto o que
  não está.
- **Checklists de prova criados.** Para cada etapa importante antes
  do lançamento, existe agora um roteiro do que precisa ser provado
  (inclusive em aparelho de verdade) antes de qualquer promessa.
- **Testes novos escritos.** Foram criados testes para defeitos já
  corrigidos, para eles não voltarem. Atenção: eles ainda vão ser
  executados no ambiente oficial — escrever o teste é o primeiro
  passo, não a prova final.

## O que ainda NÃO aconteceu

- Nenhuma versão nova foi publicada e não há download novo.
- Nenhuma das mudanças acima chegou ao seu aparelho ou à sua conta.
- As provas em aparelho de verdade (ligar pelo pendrive, atualizar,
  recuperar de um erro) continuam pendentes e são obrigatórias antes
  do lançamento.

*Quando houver uma versão para você, ela será anunciada aqui com
número, data e instruções. Até lá, desconfie de qualquer página que
ofereça "baixar o OrdaX" em nome do projeto.*

---

## Manutenção deste changelog (não vai para a página pública)

Trava editorial — este documento **não** afirma:

- lançamento, versão, data, download ou disponibilidade em nenhum
  canal, enquanto não houver publicação real decidida pelo dono;
- que algo "funciona" ou ficou "mais rápido": as mudanças acima foram
  preparadas/revisadas no código e ainda dependem de execução no
  ambiente oficial (testes/CI) e das provas físicas dos canais;
- recurso futuro como se já existisse: o que é plano entra só como
  pendência, no bloco "O que ainda NÃO aconteceu".

Regras de escrita: linguagem de usuário, sem jargão; nomes canônicos
da tela (**Conta OrdaX**, **Space/Espaços**, marca sempre **OrdaX**,
conforme [`LOCALIZATION.md`](LOCALIZATION.md)); separar o que a pessoa
percebe do que é bastidor (bastidor entra resumido e rotulado, no
máximo em 2 linhas por item); uma entrada por publicação real, nunca
por leva interna de trabalho; toda afirmação de comportamento exige
prova executada citada no changelog técnico correspondente.

Modelo para a primeira entrada real (preencher só com a palavra do
dono e prova do canal):

```markdown
## OrdaX <versão> — <data> (<canal: Web/Desktop/OS>)
Quem recebe: <público>. Como atualizar: <instrução curta>.
### Novidades
- <benefício em 1 frase, sem jargão>
### Correções
- <o que estava errado para a pessoa, e o que muda>
### Conhecido / ainda não
- <limitações honestas desta versão>
```
