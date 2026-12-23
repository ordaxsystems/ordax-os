(() => {
  "use strict";

  const SOURCE_LOCALE = "pt-BR";
  const SUPPORTED_LOCALES = Object.freeze(["pt-BR", "en-US"]);

  const STATIC_PAIRS = [
    ["Planos e benefícios", "Plans and benefits"],
    ["Chamadas MCP observadas", "Observed MCP tool calls"],
    ["Ativar este computador concederá ao MCP acesso amplo aos arquivos e pastas acessíveis pela sua sessão, terminal, processos, aplicativos, janelas e área de transferência. O acesso respeita os privilégios do seu usuário no sistema operacional e não eleva o UAC. A revogação deste computador encerra o acesso remoto.", "Activating this computer grants MCP broad access to files and folders accessible to your session, terminal, processes, applications, windows, and clipboard. Access respects your operating-system user privileges and does not elevate UAC. Revoking this computer ends remote access."],
    ["Controle completo do computador ativado.", "Full computer control activated."],
    ["Não foi possível confirmar a ativação completa. O estado foi atualizado; confira o acesso e tente novamente se necessário.", "Full activation could not be confirmed. The status was refreshed; check access and try again if needed."],
    ["Ativação não confirmada. Atualize o estado do computador antes de repetir.", "Activation was not confirmed. Refresh the computer status before trying again."],
    ["Computadores OrdaX MCP","OrdaX MCP computers"],
    ["Acesso MCP","MCP access"],
    ["Acesso","Access"],
    ["Aplicativo conectado","Connected app"],
    ["Computador totalmente ativado","Computer fully activated"],
    ["Acesso do computador","Computer access"],
    ["Acesso não ativado","Access not activated"],
    ["Acesso dos aplicativos ao computador","App access to this computer"],
    ["Nenhum aplicativo OrdaX conectado a este computador. Conecte um aplicativo antes de ativar o acesso.","No OrdaX app is connected to this computer. Connect an app before activating access."],
    ["Uma única ativação libera as operações de computador disponíveis ao MCP: arquivos, terminal, processos, aplicativos, janelas, clipboard e ferramentas locais tipadas. Não há permissões adicionais por operação.","A single activation enables the computer operations available to MCP: files, terminal, processes, applications, windows, clipboard, and typed local tools. No additional permissions are required per operation."],
    ["Estado","State"],
    ["Consultando estado do acesso","Checking access status"],
    ["Estado do acesso indisponível","Access status unavailable"],
    ["Consultando computadores","Checking computers"],
    ["Computadores indisponíveis","Computers unavailable"],
    ["Consultando a Platform.","Checking the Platform."],
    ["O cadastro não pôde ser verificado. Nenhum resultado será presumido.","The registry could not be verified. No state will be assumed."],
    ["Nenhum computador registrado","No registered computers"],
    ["A Platform confirmou que esta conta não tem dispositivos cadastrados.","The Platform confirmed that this account has no registered devices."],
    ["Online · Runtime pronto","Online · Runtime ready"],
    ["Online · Runtime não confirmado","Online · Runtime not verified"],
    ["Offline","Offline"],
    ["Sem atividade registrada","No activity recorded"],
    ["Veja computadores registrados na Platform. Presença online não significa permissão de controle remoto.","See computers registered with the Platform. Online presence does not mean remote-control permission."],
    ["Identidade do dispositivo, saúde do Runtime e grants dos aplicativos são estados distintos.","Device identity, Runtime health and application grants are separate states."],
    ["Revogar um grant OAuth não desliga nem remove o computador. A ação exige confirmação e verificação pela Platform.","Revoking an OAuth grant does not shut down or remove the computer. The action requires confirmation and verification by the Platform."],
    ["Ver autorizações de aplicativos","View application authorizations"],
    ["Autorizações","Authorizations"],
    ["Autorizações de aplicativos","Application authorizations"],
    ["Revogar autorização","Revoke authorization"],
    ["Consultando autorizações","Checking authorizations"],
    ["Autorizações indisponíveis","Authorizations unavailable"],
    ["Sem prazo de expiração","No expiration date"],
    ["Consentimento OAuth inativo","OAuth consent inactive"],
    ["Revogar","Revoke"],
    ["Reautorizar","Reauthorize"],
    ["Autorizar","Authorize"],
    ["controle completo do computador","full computer control"],
    ["controle da Surface","Surface control"],
    ["leitura do catálogo de repositórios","repository catalog read access"],
    ["Somente neste dispositivo DEV. Persistente até revogação, sem herdar privilégios de outros computadores.","Only on this DEV device. Persists until revoked, without inheriting privileges from other computers."],
    ["Autorização DEV confirmada na Platform para este dispositivo.","DEV authorization confirmed in Platform for this device."],
    ["Não foi possível confirmar o grant. Consulte novamente antes de tentar outra ação.","The grant could not be confirmed. Refresh the authorizations before trying another action."],
    ["Reautorizar perfil","Reauthorize profile"],
    ["A Platform aplicará novamente o mesmo perfil canônico atual. Nenhuma capability é escolhida no navegador.","Platform will reapply the same current canonical profile. No capability is selected in the browser."],
    ["Perfil reautorizado e verificado pela autoridade canônica.","Profile reauthorized and verified by the canonical authority."],
    ["A reautorização não foi confirmada. Consulte novamente antes de tentar outra ação.","Reauthorization was not confirmed. Refresh the authorizations before trying another action."],
    ["Reautorizar reaplica o mesmo perfil canônico atual; revogar remove apenas o grant selecionado, sem desconectar outros computadores.","Reauthorizing reapplies the same current canonical profile; revoking removes only the selected grant without disconnecting other computers."],
    ["Cliente OAuth","OAuth client"],
    ["Perfil de acesso","Access profile"],
    ["Validade","Valid until"],
    ["Nenhuma autorização ativa para este computador.","No active authorizations for this computer."],
    ["Revogar remove apenas o grant selecionado, sem desconectar outros computadores.","Revoking removes only the selected grant and does not disconnect other computers."],
    ["Autorização revogada e verificada.","Authorization revoked and verified."],
    ["A revogação não foi confirmada. Consulte novamente antes de tentar outra ação.","Revocation was not confirmed. Refresh the authorizations before trying another action."],
    ["Vincular conversa MCP a este computador","Bind MCP conversation to this computer"],
    ["O Runtime precisará confirmar a sessão. Esta ação não concede novas permissões.","The Runtime must confirm the session. This action grants no new permissions."],
    ["Vínculo solicitado. Aguarde confirmação do Runtime; controle remoto ainda não atestado.","Binding requested. Await Runtime confirmation; remote control is not yet attested."],
    ["Seleção não confirmada. Consulte novamente antes de outra tentativa.","Selection not confirmed. Check again before another attempt."],
    ["Vínculo MCP","MCP binding"],
    ["Consultando desafios e computadores autorizados.","Checking challenges and authorized computers."],
    ["Aguardando confirmação do Runtime.","Awaiting Runtime confirmation."],
    ["Este dispositivo não possui grant de ação e Runtime elegível para esta sessão.","This device lacks an eligible action grant and Runtime for this session."],
    ["Não existe um desafio único e válido aguardando seleção.","No single valid challenge awaits selection."],
    ["O dispositivo e o desafio foram verificados para seleção Owner.","The device and challenge were verified for Owner selection."],
    ["O Runtime precisará confirmar o vínculo. Esta ação não concede novas permissões. Depois da confirmação, offline ou reinício não trocam o computador vinculado.","The Runtime must confirm the binding. This action grants no new permissions. After confirmation, going offline or restarting does not switch the bound computer."],
    ["Este dispositivo não possui grant de ação e Runtime elegível para este novo vínculo.","This device does not have an action grant and eligible Runtime for this new binding."],
    ["Vincular esta conversa ao computador","Bind this conversation to the computer"],
    ["Selecione o cliente OAuth autorizado somente para um desafio pendente. O vínculo confirmado persiste na Platform até revogação explícita; offline, heartbeat atrasado ou reinício não escolhem outro computador.","Select the authorized OAuth client only for a pending challenge. The confirmed binding persists in Platform until explicit revocation; offline state, a delayed heartbeat, or a restart never selects another computer."],
    ["A criação de vínculo MCP está indisponível.","MCP binding is unavailable."],
    ["Autorizar esta conversa para o dispositivo ou instalação OrdaX","Authorize this conversation for the OrdaX device or installation"],
    ["Confira se este desafio é exatamente o mostrado pelo ChatGPT","Check that this challenge exactly matches the one shown by ChatGPT"],
    ["O Runtime precisará confirmar o vínculo. Esta ação não concede novas permissões. Depois da confirmação, a instalação escolhida não muda automaticamente quando fica offline ou reinicia.","The Runtime must confirm the binding. This grants no new permissions. Once confirmed, the selected installation does not switch automatically when it goes offline or restarts."],
    ["Desafio desta conversa — compare com o código do ChatGPT","Challenge for this conversation — compare with the code from ChatGPT"],
    ["Expira em","Expires at"],
    ["O dispositivo está elegível. Compare o código do desafio com o informado pelo ChatGPT antes de confirmar.","This device is eligible. Compare the challenge code with the one shown in ChatGPT before confirming."],
    ["Confirmar esta instalação para a conversa","Confirm this installation for the conversation"],
    ["Selecione o cliente OAuth autorizado somente para um desafio pendente. O vínculo confirmado persiste na Platform até revogação explícita; offline, heartbeat atrasado ou reinício não escolhem outra instalação.","Select the authorized OAuth client only for a pending challenge. The confirmed binding persists in Platform until explicitly revoked; going offline, delayed heartbeats or restarts never select a different installation."],
    ["Selecionar computador para esta sessão","Select computer for this session"],
    ["Vínculo MCP Owner","Owner MCP binding"],
    ["Selecione o cliente OAuth autorizado. A escolha não concede grants nem prova controle remoto.","Select the authorized OAuth client. This choice does not grant permissions or prove remote control."],
    ["Criar projeto MCP","Create MCP project"],
    ["Criar o projeto não conecta GitHub, não vincula o dispositivo e não concede permissões.","Creating the project does not connect GitHub, bind the device, or grant permissions."],
    ["Projeto criado e verificado. O próximo passo continua sendo conectar um repositório GitHub verificado.","Project created and verified. The next step is still to connect a verified GitHub repository."],
    ["O resultado da criação não foi confirmado. O estado foi consultado novamente; revise os projetos antes de tentar outra criação.","The creation result was not confirmed. State was checked again; review the projects before trying another creation."],
    ["A criação não foi confirmada e o estado atual não pôde ser consultado. Nenhuma nova tentativa será feita automaticamente.","Creation was not confirmed and current state could not be checked. No new attempt will be made automatically."],
    ["Projetos MCP","MCP projects"],
    ["Consultando projetos","Checking projects"],
    ["Projetos indisponíveis","Projects unavailable"],
    ["GitHub ainda não conectado","GitHub not connected yet"],
    ["Repositório ainda não selecionado","Repository not selected yet"],
    ["Dispositivo ainda não vinculado ao projeto","Device not yet bound to the project"],
    ["Pronto para autorizações explícitas","Ready for explicit authorizations"],
    ["Projeto","Project"],
    ["Tipo","Type"],
    ["GitHub","GitHub"],
    ["Próximo passo","Next step"],
    ["Nenhum repositório verificado","No verified repository"],
    ["Nenhum projeto foi criado neste Space.","No project has been created in this Space."],
    ["Nenhum projeto MCP foi confirmado.","No MCP project has been confirmed."],
    ["Criar um projeto apenas registra o escopo canônico. GitHub, vínculo do dispositivo e grants continuam etapas separadas.","Creating a project only registers the canonical scope. GitHub, device binding, and grants remain separate steps."],
    ["Space","Space"],
    ["Nome do projeto","Project name"],
    ["Ex.: OrdaX Platform","E.g.: OrdaX Platform"],
    ["Desenvolvimento","Development"],
    ["Geral","General"],
    ["Criativo","Creative"],
    ["Pesquisa","Research"],
    ["Negócios","Business"],
    ["Jurídico","Legal"],
    ["Nenhuma permissão é concedida por esta criação.","No permissions are granted by this creation."],
    ["Criando projeto","Creating project"],
    ["Criar projeto","Create project"],
    ["Nenhum Space administrável foi confirmado. Crie ou recupere um Space antes de criar um projeto.","No administrable Space was confirmed. Create or recover a Space before creating a project."],
    ["O estado abaixo vem da Platform. Um projeto sem GitHub verificado não autoriza execução remota.","The state below comes from the Platform. A project without verified GitHub does not authorize remote execution."],
    ["A autorização GitHub não foi confirmada. Nenhuma conexão foi criada automaticamente.","GitHub authorization was not confirmed. No connection was created automatically."],
    ["A conexão GitHub ainda não está disponível.","GitHub connection is not available yet."],
    ["GitHub verificado. Escolha um dos repositórios confirmados pela Platform.","GitHub verified. Choose one of the repositories confirmed by Platform."],
    ["A autorização GitHub não retornou repositórios disponíveis para este projeto.","GitHub authorization returned no repositories available for this project."],
    ["Os repositórios GitHub verificados não puderam ser consultados. Nenhuma seleção foi feita.","Verified GitHub repositories could not be retrieved. No selection was made."],
    ["A autorização GitHub não foi iniciada. O projeto continua sem conexão.","GitHub authorization was not started. The project remains disconnected."],
    ["Repositório GitHub verificado e conectado. O vínculo do dispositivo continua uma etapa separada.","Verified GitHub repository connected. Device binding remains a separate step."],
    ["A seleção do repositório não foi confirmada. Consulte o projeto antes de tentar outra seleção.","Repository selection was not confirmed. Check the project before trying another selection."],
    ["Verificar GitHub novamente","Verify GitHub again"],
    ["Conectar GitHub","Connect GitHub"],
    ["GitHub do projeto","Project GitHub"],
    ["Consultando repositórios GitHub verificados","Checking verified GitHub repositories"],
    ["Escolha somente entre os repositórios que o GitHub confirmou para esta autorização.","Choose only from repositories GitHub confirmed for this authorization."],
    ["Repositório GitHub","GitHub repository"],
    ["Conectar o repositório não vincula um dispositivo nem concede grants.","Connecting the repository does not bind a device or grant permissions."],
    ["Conectando repositório","Connecting repository"],
    ["Conectar repositório","Connect repository"],
    ["Nenhum repositório foi confirmado pelo GitHub nesta autorização.","No repository was confirmed by GitHub for this authorization."],
    ["A lista abaixo veio da Platform após verificação server-side no GitHub. IDs de instalação não são aceitos nesta tela.","The list below came from Platform after server-side GitHub verification. Installation IDs are not accepted on this screen."],
    ["Solicitar vínculo do projeto","Request project binding"],
    ["A Conta apenas solicita o vínculo. O Runtime deste dispositivo precisa confirmar o projeto local; nenhuma permissão é concedida agora.","Account only requests the binding. The Runtime on this device must confirm the local project; no permission is granted now."],
    ["Pedido de vínculo confirmado. O Runtime precisa reconhecer o projeto local e concluir o vínculo antes de qualquer grant.","Binding request confirmed. Runtime must recognize the local project and complete the binding before any grant."],
    ["Vínculo do dispositivo confirmado pela Platform. As autorizações de projeto continuam uma etapa explícita e separada.","Device binding confirmed by Platform. Project authorizations remain a separate explicit step."],
    ["O pedido de vínculo não foi confirmado. O estado foi consultado novamente; revise o projeto antes de outra tentativa.","The binding request was not confirmed. The state was checked again; review the project before another attempt."],
    ["O pedido de vínculo não foi confirmado e o estado atual não pôde ser consultado. Nenhuma nova tentativa será feita automaticamente.","The binding request was not confirmed and the current state could not be checked. No new attempt will be made automatically."],
    ["Aguardando Runtime","Waiting for Runtime"],
    ["Vincular a este dispositivo","Bind to this device"],
    ["O vínculo de projetos ainda não está disponível na Platform.","Project device binding is not available in the Platform yet."],
    ["Autorizar ações do projeto","Authorize project actions"],
    ["Terminal do projeto","Project terminal"],
    ["Processos do projeto","Project processes"],
    ["Blender do projeto","Project Blender control"],
    ["Continuidade do projeto","Project continuity"],
    ["Autorizações ativas","Active authorizations"],
    ["Sem expiração","No expiration"],
    ["Autorizar ações","Authorize actions"],
    ["Autorizando","Authorizing"],
    ["Nenhum cliente OAuth consentido está disponível para receber um grant de projeto.","No consented OAuth client is available to receive a project grant."],
    ["Escolha uma data de expiração ou marque Sem expiração.","Choose an expiration date or select No expiration."],
    ["A validade precisa estar no futuro e dentro de um ano.","The expiration must be in the future and within one year."],
    ["Autorização do projeto criada e verificada na Platform.","Project authorization created and verified in Platform."],
    ["A resposta do POST foi incerta, mas a autorização exata foi confirmada pela leitura canônica.","The POST response was uncertain, but the exact authorization was confirmed by the canonical read."],
    ["A autorização não foi confirmada. O estado foi consultado novamente; revise antes de tentar outra ação.","The authorization was not confirmed. State was checked again; review it before trying another action."],
    ["A autorização não foi confirmada e o estado atual não pôde ser consultado. Nenhuma nova tentativa será feita automaticamente.","The authorization was not confirmed and the current state could not be checked. No new attempt will be made automatically."],
    ["Medição ainda não disponível", "Measurement not yet available"],
    ["Consultando registros", "Retrieving records"],
    ["Nenhuma amostra disponível", "No samples available"],
    ["Somente registros observados no mês UTC. Não representam franquia, cobrança ou uso completo.", "Only observed records for the UTC month. They are not a quota, charge or complete usage."],
    ["A coleta MCP está desativada neste momento.", "MCP collection is currently disabled."],
    ["Os demais recursos e limites continuam indisponíveis até a integração dos serviços oficiais.", "Other resources and limits remain unavailable until official services are integrated."],
    ["Consulte os benefícios previstos e os valores de referência.", "Review planned benefits and reference prices."],
    ["Contratação", "Purchasing"],
    ["Spaces ativos", "Active Spaces"],
    ["Armazenamento previsto (GB)", "Planned storage (GB)"],
    ["Chamadas MCP por mês", "MCP calls per month"],
    ["Histórico previsto (dias)", "Planned history (days)"],
    ["Conectores gerenciados", "Managed connectors"],
    ["Automações ativas", "Active automations"],
    ["Capacidade de membros por Space", "Member capacity per Space"],
    ["Experiência local", "Local experience"],
    ["por organização / mês", "per organization / month"],
    ["por mês", "per month"],
    ["Uso local conforme a disponibilidade do produto.", "Local use subject to product availability."],
    ["Benefícios online previstos; contratação indisponível.", "Planned online benefits; purchasing unavailable."],
    ["Planos em preparação. Valores e capacidades de referência; nenhuma cobrança é realizada.", "Plans in preparation. Reference prices and capacities; no charges are made."],
    ["IA paga pelo cliente ou por créditos separados. Versões e backups pessoais compartilham a capacidade de arquivos. Assentos e cotas de memória serão definidos antes da contratação.", "AI is paid by the customer or with separate credits. Versions and personal backups share file capacity. Seats and memory quotas will be defined before purchasing."],
    ["Produtos e adicionais", "Products and add-ons"],
    ["Preço a definir", "Price to be defined"],
    ["Sem mensalidade", "No subscription fee"],
    ["Sistema, apps essenciais e memória locais, com dois Spaces privados.", "Local system, essential apps and memory, with two private Spaces."],
    ["Continuidade pessoal, memória em nuvem, sincronização, backup e pequeno compartilhamento.", "Personal continuity, cloud memory, sync, backup and small-scale sharing."],
    ["Maior capacidade para projetos profissionais, conectores, automações e suporte prioritário.", "More capacity for professional projects, connectors, automations and priority support."],
    ["Spaces de equipe, administração de acesso e capacidade compartilhada por organização.", "Team Spaces, access administration and shared organizational capacity."],
    ["10 mil chamadas por mês. Incluído nos planos pagos. A IA é contratada pelo cliente.", "10,000 calls per month. Included in paid plans. AI is purchased by the customer."],
    ["Armazenamento adicional", "Additional storage"],
    ["Mais 100 GB para arquivos, versões e backups pessoais.", "An additional 100 GB for files, versions and personal backups."],
    ["Chamadas MCP adicionais", "Additional MCP calls"],
    ["Pacote opcional de 10 mil chamadas. Sem cobrança automática por excedente.", "Optional 10,000-call package. No automatic overage charges."],
    ["Conversas e projetos com IA por API autorizada e créditos próprios.", "Conversations and projects with AI through authorized APIs and separate credits."],
    ["Pesquisa e computação", "Research and computing"],
    ["Pesquisa web paga, processamento de mídia e computação com orçamento próprio.", "Paid web research, media processing and computing with separate budgets."],
    ["Módulos empresariais", "Business modules"],
    ["Food, Fabrication e outros módulos possuem benefícios, implantação e contratos próprios.", "Food, Fabrication and other modules have their own benefits, deployment and contracts."],
    ["Conteúdo especializado", "Specialized content"],
    ["Packs comerciais e conectores premium conforme licença e disponibilidade.", "Commercial packs and premium connectors subject to licensing and availability."],
    ["Fechar aviso", "Dismiss notice"],
    ["Esta ação não é executada na demonstração. Nenhuma alteração foi aplicada.", "This action is not performed in the demo. No changes were applied."],
    ["Ampliar telefone", "Expand phone"],
    ["Explore o OrdaX no telefone", "Explore OrdaX on your phone"],
    ["Abra o menu para navegar entre os aplicativos. Os dados são de exemplo.", "Open the menu to browse the apps. The data is illustrative."],
    ["Explore a Central, os espaços e os aplicativos com dados de exemplo.", "Explore Central, spaces and apps with example data."],
    ["Arquivos de exemplo", "Example files"],
    ["Explore o OrdaX por dentro.", "Explore inside OrdaX."],
    ["Seus arquivos", "Your files"],
    ["Amplie o notebook ou o telefone para navegar pela Central, abrir Espaços e conferir aplicativos com dados de exemplo.", "Expand the laptop or phone to browse Central, open Spaces, and explore apps with sample data."],
    ["02 / WEB COMPACTO", "02 / COMPACT WEB"],
    ["Interface responsiva", "Responsive interface"],
    ["Interface do produto com dados fictícios. Esta demonstração não conecta sua conta, não acessa arquivos e não executa IA. O cenário Aurora contém respostas predefinidas.", "Product interface with fictional data. This demo does not connect your account, access files or run AI. The Aurora scenario contains predefined responses."],
    ["01 · Cenário Aurora", "01 · Aurora scenario"],

    ["Bom dia.", "Good morning."],
    ["Boa tarde.", "Good afternoon."],
    ["Boa noite.", "Good evening."],
    ["Conta e identidade", "Account and identity"],
    ["Prévia de um recurso planejado", "Preview of a planned feature"],
    ["Configurações", "Settings"],
    ["Aplicativos e navegação", "Apps and navigation"],
    ["Acessar OrdaX Web", "Open OrdaX Web"],
    ["OrdaX Web", "OrdaX Web"],
    ["OrdaX OS", "OrdaX OS"],
    ["Espaço pessoal OrdaX", "OrdaX personal space"],
    ["/ não disponível", "/ unavailable"],
    ["ESPAÇO PESSOAL", "PERSONAL SPACE"],
    ["Buscar na minha conta", "Search my account"],
    ["Todos os seus mundos.", "All your worlds."],
    ["O seu universo começa aqui.", "Your universe begins here."],
    ["Sua conta OrdaX", "Your OrdaX account"],
    ["Pessoal", "Personal"],
    ["Mais possibilidades.", "More possibilities."],
    ["Um só lugar.", "One place."],
    ["Seu plano e seus benefícios ficam disponíveis aqui.", "Your plan and benefits will appear here."],
    ["Ver assinatura", "View subscription"],
    ["Seus recursos, na medida do seu universo.", "Your resources, tailored to your universe."],
    ["Aguardando dados de consumo", "Awaiting usage data"],
    ["Nenhuma informação de cobrança conectada.", "No billing information connected."],
    ["Uma visão dos seus recursos ao longo do tempo.", "A view of your resources over time."],
    ["Inteligência artificial", "Artificial intelligence"],
    ["Explorar consumo", "Explore usage"],
    ["Gerenciar segurança", "Manage security"],
    ["Seu acesso. Seu controle.", "Your access. Your control."],
    ["Mantenha sua identidade protegida em todos os seus dispositivos.", "Keep your identity protected across all your devices."],
    ["Verificação em duas etapas", "Two-step verification"],
    ["Sessões e dispositivos", "Sessions and devices"],
    ["Ctrl K", "Ctrl K"],
    ["A edição de nome, foto e outros dados exige o serviço oficial de perfil, ainda não disponível nesta página.", "Editing your name, photo, and other details requires the official profile service, which is not yet available on this page."],
    ["Recolher navegação", "Collapse navigation"],
    ["Expandir navegação", "Expand navigation"],
    ["Localização na conta", "Account location"],
    ["Informação da sessão autenticada", "Verified session information"],
    ["Informações disponíveis da conta", "Available account information"],
    ["Identidade", "Identity"],
    ["Conta OrdaX", "OrdaX Account"],
    ["Plano atual", "Current plan"],
    ["Não confirmado", "Not confirmed"],
    ["Não verificados", "Not verified"],
    ["Seu universo em resumo", "Your universe at a glance"],
    ["Visão geral da conta", "Account overview"],
    ["SEU UNIVERSO, CONECTADO", "YOUR UNIVERSE, CONNECTED"],
    ["Sua identidade, assinatura e recursos. Tudo em um só lugar.", "Your identity, subscription and resources. All in one place."],
    ["Sua identidade e seus recursos.", "Your identity and resources."],
    ["UMA CONTA. TODOS OS SEUS MUNDOS.", "ONE ACCOUNT. ALL YOUR WORLDS."],
    ["Atividade de consumo: dados não disponíveis", "Usage activity: data unavailable"],
    ["Atividade de consumo", "Usage activity"],
    ["Este mês", "This month"],
    ["Seu consumo aparecerá aqui", "Your usage will appear here"],
    ["Nenhuma medição confirmada", "No confirmed measurements"],
    ["Gerencie sua conta", "Manage your account"],
    ["Seu perfil, suas conexões e suas preferências.", "Your profile, connections, and preferences."],
    ["Fechar menu", "Close menu"],
    ["Fechar diálogo", "Close dialog"],
    ["Buscar dados, assinatura, consumo...", "Search data, subscription, usage..."],
    ["CENTRAL DE CONTA", "ACCOUNT CENTER"],
    ["Sua conta. Seu espaço.", "Your account. Your space."],
    ["Uma identidade para acessar e gerenciar seus serviços OrdaX.", "One identity to access and manage your OrdaX services."],
    ["Ver dados pessoais", "View personal details"],
    ["ASSINATURA ORDAX", "ORDAX SUBSCRIPTION"],
    ["Uma experiência que evolui com você.", "An experience that evolves with you."],
    ["Assinaturas pagas em preparação", "Paid subscriptions in preparation"],
    ["Conheça as opções de assinatura disponíveis no catálogo.", "Discover the subscription options in the catalog."],
    ["FATURAMENTO DA CONTA", "ACCOUNT BILLING"],
    ["Sem cobrança confirmada", "No confirmed charges"],
    ["Pagamentos e faturas aparecerão quando o serviço estiver disponível.", "Payments and invoices will appear when the service is available."],
    ["IA, armazenamento e serviços em um só lugar.", "AI, storage, and services in one place."],
    ["Dados pessoais e informações da conta", "Personal information and account details"],
    ["Proteção, senha e sessões autorizadas", "Protection, password and authorized sessions"],
    ["Vínculos e sessões da identidade", "Identity device links and sessions"],
    ["Controle das informações da conta", "Control over your account information"],
    ["Conexões e autorizações", "Connections and authorizations"],
    ["Idioma e comunicações", "Language and communications"],
    ["Avisos e eventos confirmados", "Confirmed notices and events"],
    ["Uso e sincronização de dados", "Data usage and synchronization"],
    ["Informações e orientações", "Information and guidance"],
    ["Meu perfil", "My profile"],
    ["Meus dispositivos", "My devices"],
    ["Minha Conta OrdaX: dados pessoais, assinatura, consumo, pagamentos, segurança e privacidade.", "My OrdaX Account: personal details, subscriptions, usage, payments, security and privacy."],
    ["Minha Conta", "My Account"],
    ["CONTA ORDA X / IDENTIDADE", "ORDA X ACCOUNT / IDENTITY"],
    ["Seu espaço começa pela sua identidade.", "Your space starts with your identity."],
    ["Consulte sua Conta OrdaX com sessão verificada pelo servidor. A página pública e o OrdaX Web permanecem experiências separadas.", "Access your OrdaX Account with a server-verified session. The public website and OrdaX Web remain separate experiences."],
    ["Minha Conta OrdaX", "My OrdaX Account"],
    ["Verificando sua sessão", "Verifying your session"],
    ["Consultando o serviço oficial de identidade.", "Checking the official identity service."],
    ["Sessão autenticada", "Authenticated session"],
    ["SESSÃO AUTENTICADA", "AUTHENTICATED SESSION"],
    ["E-mail da conta", "Account email"],
    ["Sua sessão é validada no servidor. Senhas e tokens não são apresentados nesta página.", "Your session is verified on the server. Passwords and tokens are never displayed on this page."],
    ["Encerrar sessão", "Sign out"],
    ["Sair da conta", "Sign out of account"],
    ["Opções da conta", "Account options"],
    ["Sua sessão não está ativa. Entre para acessar os dados da sua conta.", "Your session is not active. Sign in to access your account details."],
    ["Entrar na Conta OrdaX", "Sign in to your OrdaX Account"],
    ["Não foi possível verificar sua sessão. Nenhum dado pessoal será exibido até a conexão ser restabelecida.", "We could not verify your session. No personal data will be shown until the connection is restored."],
    ["Tentar novamente", "Try again"],
    ["Outros recursos em desenvolvimento", "More features in development"],
    ["OrdaX Web, dispositivos, sincronização, backup e continuidade não são ativados por este portal de identidade.", "OrdaX Web, devices, synchronization, backup, and continuity are not enabled by this identity portal."],
    ["Voltar ao site da OrdaX", "Return to the OrdaX website"],
    ["E-mail confirmado. Entre na sua Conta OrdaX para continuar.", "Email confirmed. Sign in to your OrdaX Account to continue."],
    ["O link de confirmação expirou ou já foi usado. Entre normalmente se seu e-mail já estiver confirmado.", "The confirmation link has expired or has already been used. Sign in normally if your email is already confirmed."],
    ["Não foi possível verificar o e-mail agora. Tente novamente mais tarde.", "We could not verify your email right now. Please try again later."],
    ["A verificação de segurança não foi concluída. Refaça a verificação e tente entrar novamente.", "The security check was not completed. Complete the check again and try signing in again."],
    ["A verificação de segurança está temporariamente indisponível. Tente novamente mais tarde.", "The security check is temporarily unavailable. Please try again later."],
    ["A verificação de segurança não foi concluída. Refaça a verificação antes de criar sua conta.", "The security check was not completed. Complete the check again before creating your account."],
    ["A verificação de segurança falhou. Tente novamente.", "The security check failed. Please try again."],
    ["Entre na sua Conta OrdaX com autenticação segura.", "Sign in to your OrdaX Account securely."],
    ["Entre com sua identidade OrdaX. A segurança da sessão é validada pelo serviço oficial; novos recursos serão disponibilizados gradualmente.", "Sign in with your OrdaX identity. Session security is verified by the official service; more features will become available gradually."],
    ["Privacidade e controle", "Privacy and control"],
    ["Informe seu e-mail e senha para continuar. A disponibilidade do serviço é verificada automaticamente.", "Enter your email and password to continue. Service availability is verified automatically."],
    ["Verificando conexão segura", "Checking secure connection"],
    ["Consultando o serviço de identidade OrdaX.", "Contacting the OrdaX identity service."],
    ["Conclua a verificação de segurança para habilitar o botão.", "Complete the security check to enable the button."],
    ["Crie sua Conta OrdaX.", "Create your OrdaX Account."],
    ["Crie sua Conta OrdaX com segurança.", "Create your OrdaX Account securely."],
    ["Comece com seu e-mail e uma senha segura. Leia os documentos vigentes antes de criar a conta.", "Start with your email and a secure password. Read the current documents before creating your account."],
    ["Consultando o serviço de identidade e a política de cadastro.", "Checking the identity service and registration policy."],
    ["Seu espaço.", "Your space."],
    ["Sua identidade.", "Your identity."],
    ["Sua Conta OrdaX reúne identidade e continuidade em um só lugar. O estado do acesso é verificado nesta página antes de liberar qualquer formulário.", "Your OrdaX Account brings identity and continuity into one place. Access status is checked on this page before any form is enabled."],
    ["Recursos planejados para a Conta OrdaX", "Features planned for the OrdaX Account"],
    ["01 / ACESSO", "01 / ACCESS"],
    ["Uma identidade para seus projetos", "One identity for your projects"],
    ["02 / SEGURANÇA", "02 / SECURITY"],
    ["Sessão protegida pelo servidor", "Server-protected session"],
    ["03 / CONTROLE", "03 / CONTROL"],
    ["Recuperação e privacidade", "Recovery and privacy"],
    ["Atalhos para sua conta", "Account shortcuts"],
    ["Recuperar acesso", "Recover access"],
    ["A disponibilidade é confirmada pelo serviço real antes que você possa informar e-mail e senha.", "Availability is confirmed by the real service before you can enter your email and password."],
    ["Uma conta.", "One account."],
    ["Novas possibilidades.", "New possibilities."],
    ["Seu acesso começa com um cadastro verificável: documentos vigentes, proteção contra abuso e uma sessão real. Sem contas simuladas.", "Your access begins with verifiable registration: current documents, abuse protection, and a real session. No simulated accounts."],
    ["Proteções necessárias para criar uma conta", "Protection required to create an account"],
    ["01 / IDENTIDADE", "01 / IDENTITY"],
    ["E-mail e senha protegidos", "Protected email and password"],
    ["02 / CONFIANÇA", "02 / TRUST"],
    ["Documentos vigentes e aceite informado", "Current documents and informed consent"],
    ["03 / SEGURANÇA", "03 / SECURITY"],
    ["Verificação contra abuso", "Abuse-prevention verification"],
    ["Já tenho uma conta", "I already have an account"],
    ["Os campos aparecem somente após a confirmação da identidade, da segurança e das políticas de cadastro.", "The fields appear only after identity, security, and registration policies have been verified."],
    ["Ir para o conteúdo", "Skip to content"],
    ["OrdaX — início", "OrdaX — home"],
    ["Navegação principal", "Primary navigation"],
    ["Rodapé", "Footer"],
    ["Início", "Home"],
    ["Experiência", "Experience"],
    ["Sistema", "System"],
    ["Dispositivos", "Devices"],
    ["Intelligence", "Intelligence"],
    ["Entrar", "Sign in"],
    ["Download", "Download"],
    ["Criar conta", "Create account"],
    ["Licenças", "Licenses"],
    ["Privacidade", "Privacy"],
    ["Termos", "Terms"],
    ["Conheça o OrdaX", "Discover OrdaX"],
    ["Conhecer o USB", "Learn about USB"],
    ["OrdaX — ideias organizam realidades", "OrdaX — ideas organize realities"],
    ["OrdaX — um sistema pensado para manter arquivos, apps, atualizações e recuperação em uma experiência simples.", "OrdaX — a system designed to keep files, apps, updates, and recovery in one simple experience."],
    ["ORDA X · EM DESENVOLVIMENTO", "ORDA X · IN DEVELOPMENT"],
    ["Seu trabalho.", "Your work."],
    ["Em outra dimensão.", "In another dimension."],
    ["Projetos, contexto e inteligência. Um espaço para pensar além.", "Projects, context, and intelligence. A space to think beyond."],
    ["Explorar a experiência", "Explore the experience"],
    ["Conhecer o OrdaX OS — USB", "Discover OrdaX OS — USB"],
    ["Demonstração com dados de exemplo. Sem instalar.", "Demo with sample data. No installation required."],
    ["UM OLHAR PARA O ORDA X", "A LOOK AT ORDA X"],
    ["Não é só para olhar.", "It is not just for looking."],
    ["Explore.", "Explore."],
    ["Do contexto à decisão. Explore um projeto com Intelligence.", "From context to decision. Explore a project with Intelligence."],
    ["Área de trabalho", "Workspace"],
    ["01 · Projetos", "01 · Projects"],
    ["02 · Intelligence", "02 · Intelligence"],
    ["03 · Contexto", "03 · Context"],
    ["01 / NOTEBOOK", "01 / NOTEBOOK"],
    ["02 / MOBILE", "02 / MOBILE"],
    ["Conceito · Em breve", "Concept · Coming soon"],
    ["Explore o projeto Aurora e prepare uma análise de exemplo.", "Explore the Aurora project and prepare a sample analysis."],
    ["Ampliar notebook", "Expand notebook"],
    ["↻ Recomeçar", "↻ Restart"],
    ["Demonstração conceitual com dados fictícios e respostas de IA predefinidas; não executa inferência. Sincronização simulada nesta prévia. Mobile está em desenvolvimento.", "Concept demo with fictional data and predefined AI responses; no inference is executed. Synchronization is simulated in this preview. Mobile is in development."],
    ["Explore a área de trabalho", "Explore the workspace"],
    ["Em telas pequenas, deslize na horizontal para explorar o notebook.", "On small screens, swipe horizontally to explore the notebook."],
    ["Fechar ×", "Close ×"],
    ["Ative JavaScript para explorar a demonstração.", "Enable JavaScript to explore the demo."],
    ["Conheça o caminho USB do MVP.", "Learn about the MVP USB path."],
    ["ESPAÇO PARA O QUE IMPORTA", "SPACE FOR WHAT MATTERS"],
    ["Menos dispersão.", "Less distraction."],
    ["Mais intenção.", "More intention."],
    ["Um ambiente para organizar o trabalho, desenvolver ideias e encontrar o próximo passo.", "An environment to organize work, develop ideas, and find the next step."],
    ["01 / ORGANIZAR", "01 / ORGANIZE"],
    ["Projetos com contexto.", "Projects with context."],
    ["Objetivos, referências e próximos passos reunidos. Explore essa visão no projeto de exemplo.", "Goals, references, and next steps together. Explore this view in the sample project."],
    ["Arquivos", "Files"],
    ["Notas", "Notes"],
    ["02 / EXPLORAR", "02 / EXPLORE"],
    ["Inteligência perto do trabalho.", "Intelligence close to the work."],
    ["Ordax Intelligence é parte do MVP USB, com inferência local. Aqui você explora uma simulação consultiva, sem executar modelos.", "OrdaX Intelligence is part of the USB MVP with local inference. Here you explore a consultative simulation without running models."],
    ["Internet", "Internet"],
    ["Ajustes", "Settings"],
    ["03 / CONTINUAR", "03 / CONTINUE"],
    ["Uma base para seguir em frente.", "A foundation to keep moving forward."],
    ["Atualizações oficiais e recuperação fazem parte do caminho do MVP. A validação física está em andamento.", "Official updates and recovery are part of the MVP path. Physical validation is in progress."],
    ["Recuperação", "Recovery"],
    ["COMEÇA PELO USB", "IT STARTS WITH USB"],
    ["Seu computador.", "Your computer."],
    ["Uma nova perspectiva.", "A new perspective."],
    ["A imagem oficial completa do OrdaX para USB ainda está em preparação; o seed atual é somente bootstrap.", "The complete official OrdaX USB image is still being prepared; the current seed is bootstrap only."],
    ["Conhecer o estado da distribuição USB", "View USB distribution status"],
    ["Downloads públicos aparecem somente quando uma release autorizada estiver disponível.", "Public downloads appear only when an authorized release is available."],
    ["Foco do Stable/MVP", "Stable/MVP focus"],
    ["Em preparação", "In preparation"],
    ["OrdaX Web e OrdaX Mobile", "OrdaX Web and OrdaX Mobile"],
    ["Continuidade entre telas", "Continuity across screens"],
    ["Em breve", "Coming soon"],
    ["OrdaX Desktop", "OrdaX Desktop"],
    ["Mais um modo de acesso", "Another access mode"],
    ["Futuro", "Future"],
    ["IDEIAS ORGANIZAM REALIDADES", "IDEAS ORGANIZE REALITIES"],
    ["O próximo espaço", "The next space"],
    ["é o seu.", "is yours."],
    ["Voltar à experiência", "Back to the experience"],
    ["Um sistema em construção. Uma visão em movimento.", "A system under construction. A vision in motion."],
    ["ORDA X · PROTÓTIPO", "ORDA X · PROTOTYPE"],

    ["Escolha entre o OrdaX Desktop para Windows em homologação e o OrdaX OS por USB, conforme a disponibilidade oficial.","Choose between OrdaX Desktop for Windows in validation and OrdaX OS on USB, subject to official availability."],
    ["ORDA X / FORMAS DE COMEÇAR","ORDA X / WAYS TO START"],
    ["Seu OrdaX.","Your OrdaX."],
    ["Escolha como começar.","Choose how to get started."],
    ["Use o Desktop no Windows ou prepare o OrdaX OS para iniciar pelo pendrive. São instalações diferentes, com disponibilidade própria.","Use Desktop on Windows or prepare OrdaX OS to boot from a USB drive. They are separate installations, with different availability."],
    ["Conhecer o Desktop","Explore Desktop"],
    ["DESKTOP WINDOWS · HOMOLOGAÇÃO  /  OS USB · EM PREPARAÇÃO","WINDOWS DESKTOP · VALIDATION / USB OS · IN PREPARATION"],
    ["Escolha o modo de instalação","Choose installation mode"],
    ["Desktop para Windows","Desktop for Windows"],
    ["OrdaX OS por USB","OrdaX OS on USB"],
    ["USAR NO WINDOWS · SEM PENDRIVE","USE ON WINDOWS · NO USB DRIVE"],
    ["Uma aplicação Windows com interface Native e serviços locais. Não substitui o Windows e não grava o disco como sistema operacional.","A Windows application with a Native interface and local services. It does not replace Windows or install a new operating system on your drive."],
    ["Homologação técnica · Windows x64","Technical validation · Windows x64"],
    ["Instalador de avaliação","Evaluation installer"],
    ["O Desktop já tem builds Windows com teste de instalação e atualização NSIS no GitHub Actions. Ainda não existe uma versão pública assinada e autorizada no catálogo OrdaX.","Windows builds of Desktop have passed NSIS installation and upgrade tests on GitHub Actions. There is not yet a signed, authorized public version in the OrdaX catalog."],
    ["Consultar builds oficiais de homologação","View official validation builds"],
    ["No GitHub, abra a execução bem-sucedida mais recente da branch main e procure o artefato","On GitHub, open the most recent successful main-branch run and find the artifact"],
    ["O acesso aos artefatos pode exigir uma conta GitHub. A disponibilidade é temporária; não é um download público homologado.","Artifact access may require a GitHub account. Availability is temporary; this is not an approved public download."],
    ["Teste o produto real","Test the real product"],
    ["Baixe o artefato do build Windows aprovado e confira a revisão da execução.","Download the artifact from a successful Windows build and check its source revision."],
    ["Extraia o instalador e instale no Windows x64; não é necessário preparar USB.","Extract the installer and install it on Windows x64; no USB drive is needed."],
    ["Abra o OrdaX, percorra o primeiro uso e experimente a Surface, a Conta local e a Aura conforme os serviços disponíveis.","Open OrdaX, complete first-run setup, and try Surface, local Account and Aura according to available services."],
    ["Verifique o estado dos serviços e a atualização. Registre falhas observadas no computador, não apenas no CI.","Check service and update status. Report failures observed on the computer, not only in CI."],
    ["Antes de instalar:","Before installing:"],
    ["o instalador de homologação ainda não é uma release pública com assinatura de distribuição. Não desative proteções do Windows para executá-lo. A Aura local e os aplicativos externos dependem de seus próprios gates e podem não estar totalmente disponíveis. Uma versão pública aparecerá apenas quando aprovada pelo publicador oficial.","the validation installer is not yet a publicly released, distribution-signed version. Do not disable Windows protections to run it. Local Aura and external apps depend on their own gates and may not be fully available. A public version will appear only after official publisher approval."],
    ["Aplicação para Windows com interface e serviços reais. Instalador de homologação disponível para testes; publicação final ainda pendente.","Windows application with a real interface and services. A validation installer is available for testing; public release is still pending."],
    ["Em homologação","Under validation"],
    ["Como testar no Windows","How to test on Windows"],

    ["Download — OrdaX", "Download — OrdaX"],
    ["A distribuição do OrdaX OS por uma imagem oficial completa ainda está em preparação.", "OrdaX OS distribution through a complete official image is still being prepared."],
    ["Downloads públicos autorizados", "Authorized public downloads"],
    ["Antes de preparar", "Before preparing"],
    ["ORDA X / PREPARAR USB", "ORDA X / PREPARE USB"],
    ["Seu OrdaX", "Your OrdaX"],
    ["começa no USB.", "starts on USB."],
    ["Inicie o sistema pelo pendrive.", "Boot the system from the USB drive."],
    ["Conhecer a preparação", "Learn about preparation"],
    ["STABLE/MVP · EM PREPARAÇÃO", "STABLE/MVP · IN PREPARATION"],
    ["Imagem conceitual", "Concept image"],
    ["O PRIMEIRO PASSO", "THE FIRST STEP"],
    ["Um app para preparar seu USB.", "An app to prepare your USB drive."],
    ["Consultando disponibilidade pública", "Checking public availability"],
    ["Os downloads aparecem aqui quando houver uma publicação autorizada.", "Downloads appear here when an authorized publication is available."],
    ["Ative JavaScript para consultar o catálogo. Nenhum download pode ser exibido sem verificar sua disponibilidade.", "Enable JavaScript to check the catalog. No download can be shown without verifying its availability."],
    ["Compatibilidade, tamanho e integridade acompanham cada arquivo publicado.", "Compatibility, size, and integrity information accompany every published file."],
    ["A release Stable", "The Stable release"],
    ["Uma preparação guiada, do arquivo oficial ao primeiro boot.", "A guided preparation flow, from the official file to the first boot."],
    ["Origem verificada", "Verified origin"],
    ["A assinatura da release é conferida antes da preparação.", "The release signature is checked before preparation."],
    ["Integridade conferida", "Integrity verified"],
    ["Os arquivos e a mídia preparada passam por verificação.", "The files and prepared media are verified."],
    ["O sistema roda pelo USB", "The system runs from USB"],
    ["No MVP, você usa o OrdaX diretamente pelo pendrive.", "In the MVP, you use OrdaX directly from the USB drive."],
    ["EM TRÊS PASSOS", "IN THREE STEPS"],
    ["Do download ao primeiro boot.", "From download to first boot."],
    ["SIMPLES. SEGURO. PORTÁTIL.", "SIMPLE. SECURE. PORTABLE."],
    ["Os detalhes do arquivo acompanham a publicação.", "File details accompany the publication."],
    ["Conferir e preparar o USB", "Verify and prepare the USB"],
    ["A preparação apaga o conteúdo do USB escolhido. Confirme somente o dispositivo correto.", "Preparation erases the contents of the selected USB drive. Confirm only the correct device."],
    ["Iniciar e usar pelo pendrive", "Boot and use from the USB drive"],
    ["Depois da gravação e verificação, reinicie o computador e selecione o USB no menu de boot.", "After writing and verification, restart the computer and select the USB drive from the boot menu."],
    ["O primeiro uso oferece conta e rede opcionais.", "First use offers optional account and network setup."],
    ["A preparação apaga o pendrive escolhido.", "Preparation erases the selected USB drive."],
    ["Entrar é opcional", "Signing in is optional"],
    ["Download e primeiro uso não exigem conta online.", "Download and first use do not require an online account."],
    ["Conhecer o acesso à conta ↗", "Learn about account access ↗"],
    ["Integridade antes da gravação", "Integrity before writing"],
    ["Licenças e código-fonte", "Licenses and source code"],
    ["Seu sistema. Novas possibilidades.", "Your system. New possibilities."],

    ["Entrar — OrdaX", "Sign in — OrdaX"],
    ["Acesso seguro à Conta OrdaX.", "Secure access to your OrdaX Account."],
    ["Modos do produto", "Product modes"],
    ["Documentação da conta", "Account documentation"],
    ["CONTA ORDA X", "ORDA X ACCOUNT"],
    ["Um acesso.", "One sign-in."],
    ["Seu OrdaX inteiro.", "Your entire OrdaX."],
    ["Quando o acesso público for ativado, sua identidade poderá acompanhar projetos, preferências e dispositivos pelos modos OrdaX.", "When public access is enabled, your identity can follow projects, preferences, and devices across OrdaX modes."],
    ["Web", "Web"],
    ["Mobile", "Mobile"],
    ["USB", "USB"],
    ["Uma identidade, com controle seu.", "One identity, under your control."],
    ["Privacidade, sessão e recuperação seguem o mesmo contrato seguro em todos os modos.", "Privacy, sessions, and recovery follow the same secure contract across all modes."],
    ["ACESSO SEGURO", "SECURE ACCESS"],
    ["Entrar na", "Sign in to your"],
    ["Conta OrdaX.", "OrdaX Account."],
    ["Continue de onde parou quando o acesso público estiver disponível.", "Continue where you left off when public access becomes available."],
    ["Acesso temporariamente indisponível", "Sign-in temporarily unavailable"],
    ["Não foi possível liberar o acesso agora. Tente novamente mais tarde.", "Sign-in could not be enabled right now. Please try again later."],
    ["E-mail", "Email"],
    ["Senha", "Password"],
    ["Esqueci minha senha", "Forgot my password"],
    ["Entrar com segurança", "Sign in securely"],
    ["Verificação anti-automação", "Anti-automation verification"],
    ["Esta página não coleta credenciais enquanto o serviço real de identidade não estiver conectado.", "This page does not collect credentials until the real identity service is connected."],
    ["NOVO NA ORDAX?", "NEW TO ORDAX?"],
    ["Prepare sua futura conta.", "Prepare your future account."],
    ["Conhecer o cadastro", "Learn about registration"],
    ["Seu sistema. Sua identidade.", "Your system. Your identity."],
    ["voce@exemplo.com", "you@example.com"],
    ["Sua senha", "Your password"],

    ["Criar conta — OrdaX", "Create account — OrdaX"],
    ["Criação da futura Conta OrdaX.", "Create your future OrdaX Account."],
    ["Crie uma senha", "Create a password"],
    ["CONTA ORDA X / PRIMEIRO PASSO", "ORDA X ACCOUNT / FIRST STEP"],
    ["Comece pelo", "Start with"],
    ["seu espaço.", "your space."],
    ["Uma futura identidade para organizar projetos, preferências e acesso aos modos OrdaX quando o serviço público estiver pronto.", "A future identity to organize projects, preferences, and access to OrdaX modes when the public service is ready."],
    ["Uma conta para os modos do produto.", "One account for product modes."],
    ["Sessão e recuperação sob o mesmo contrato.", "Session and recovery under the same contract."],
    ["Seu acesso começa com clareza.", "Your access starts with clarity."],
    ["O portal só cria contas quando a identidade real e os documentos públicos estiverem prontos.", "The portal creates accounts only when the real identity service and public documents are ready."],
    ["NOVA CONTA", "NEW ACCOUNT"],
    ["Crie sua", "Create your"],
    ["Registre seu acesso quando o cadastro público estiver disponível.", "Register your access when public registration becomes available."],
    ["Cadastro temporariamente indisponível", "Registration temporarily unavailable"],
    ["Não foi possível liberar o cadastro agora. Tente novamente mais tarde.", "Registration could not be enabled right now. Please try again later."],
    ["Use pelo menos 12 caracteres.", "Use at least 12 characters."],
    ["Leia os Termos e a Política de Privacidade antes de criar sua conta:", "Read the Terms and Privacy Policy before creating your account:"],
    ["Li e aceito os Termos de Uso e a Política de Privacidade.", "I have read and accept the Terms of Use and Privacy Policy."],
    ["Criar conta com segurança", "Create account securely"],
    ["O portal não cria usuários apenas no navegador. Seus dados só serão enviados ao serviço aprovado.", "The portal does not create users only in the browser. Your data will be sent only to the approved service."],
    ["JÁ TEM UMA CONTA?", "ALREADY HAVE AN ACCOUNT?"],
    ["Entre e continue sua experiência.", "Sign in and continue your experience."],
    ["Ir para entrar", "Go to sign in"],

    ["Conta — OrdaX", "Account — OrdaX"],
    ["Área autenticada da Conta OrdaX.", "Authenticated OrdaX Account area."],
    ["Sua área OrdaX fica aqui, não na página inicial pública.", "Your OrdaX area lives here, not on the public landing page."],
    ["Esta rota é reservada à experiência autenticada do usuário. Perfil e sessão só aparecem quando os serviços reais estiverem habilitados. Web, Mobile, sincronização, backup e continuidade permanecem “Em breve”.", "This route is reserved for the authenticated user experience. Profile and session appear only when the real services are enabled. Web, Mobile, sync, backup, and continuity remain “Coming soon”."],
    ["ACESSO PROTEGIDO", "PROTECTED ACCESS"],
    ["Área da conta ainda indisponível", "Account area is not available yet"],
    ["Sessão real obrigatória", "Real session required"],
    ["O portal não simula dados de usuário, dispositivos, sincronização, assinatura ou uma sessão local. Enquanto a identidade pública não estiver pronta, esta área permanece fechada.", "The portal does not simulate user data, devices, synchronization, subscriptions, or a local session. Until public identity is ready, this area remains closed."],
    ["OrdaX Web, Mobile, sincronização, backup e continuidade entre dispositivos serão ativados somente quando os serviços reais existirem.", "OrdaX Web, Mobile, synchronization, backup, and continuity across devices will be enabled only when the real services exist."],
    ["Sem preços ou planos definidos", "No pricing or plans defined"],
    ["O MVP não implementa cobrança, tiers comerciais nem limite comercial de dispositivos. A arquitetura fica preparada para serviços futuros sem cobrar arbitrariamente pelo segundo dispositivo.", "The MVP does not implement billing, commercial tiers, or commercial device limits. The architecture remains ready for future services without arbitrarily charging for a second device."],
    ["Ir para Entrar", "Go to Sign in"],
    ["Voltar para a landing page", "Back to the landing page"],
    ["A raiz pública continua sendo a landing page.", "The public root remains the landing page."],

    ["Recuperar conta — OrdaX", "Recover account — OrdaX"],
    ["Recuperação da Conta OrdaX.", "OrdaX Account recovery."],
    ["Recupere o acesso sem expor sua sessão ao navegador.", "Recover access without exposing your session to the browser."],
    ["O pedido é enviado ao owner real de identidade. A conclusão usa uma sessão de recuperação protegida pelo servidor.", "The request is sent to the real identity owner. Completion uses a server-protected recovery session."],
    ["RECUPERAÇÃO", "RECOVERY"],
    ["Solicitar recuperação", "Request recovery"],
    ["Recuperação temporariamente indisponível", "Recovery temporarily unavailable"],
    ["Não foi possível liberar a recuperação agora. Tente novamente mais tarde.", "Recovery could not be enabled right now. Please try again later."],
    ["Enviar instruções", "Send instructions"],
    ["Lembrou a senha?", "Remembered your password?"],
    ["Voltar para entrar", "Back to sign in"],
    ["Documentação de conta:", "Account documentation:"],
    ["Recuperação sem tokens de sessão no JavaScript.", "Recovery without session tokens in JavaScript."],

    ["Nova senha — OrdaX", "New password — OrdaX"],
    ["Definição de nova senha da Conta OrdaX.", "Set a new OrdaX Account password."],
    ["Defina uma nova senha para sua conta.", "Set a new password for your account."],
    ["Esta etapa só funciona depois que o servidor valida o link enviado por e-mail e cria uma sessão de recuperação curta e protegida.", "This step works only after the server validates the emailed link and creates a short, protected recovery session."],
    ["NOVA SENHA", "NEW PASSWORD"],
    ["Atualizar senha", "Update password"],
    ["Alteração de senha indisponível", "Password change unavailable"],
    ["Não foi possível liberar a alteração de senha agora. Tente novamente mais tarde.", "Password changes could not be enabled right now. Please try again later."],
    ["Nova senha", "New password"],
    ["Confirmar nova senha", "Confirm new password"],
    ["Salvar nova senha", "Save new password"],
    ["O link expirou?", "Did the link expire?"],
    ["Solicitar novamente", "Request again"],
    ["Sessão de recuperação curta e server-side.", "Short, server-side recovery session."],

    ["Licenças e código aberto — OrdaX", "Licenses and open source — OrdaX"],
    ["Licenças, componentes de terceiros e código-fonte de conformidade das releases OrdaX.", "Licenses, third-party components, and compliance source code for OrdaX releases."],
    ["Conformidade de releases públicas", "Public release compliance"],
    ["LICENÇAS · CÓDIGO ABERTO", "LICENSES · OPEN SOURCE"],
    ["Transparência por release", "Transparency by release"],
    ["Cada release pública deverá trazer seu inventário de software, avisos de terceiros e o pacote de código-fonte exigido pelos componentes distribuídos. Esses artefatos são vinculados à mesma release por tamanho e SHA-256.", "Each public release must include its software inventory, third-party notices, and the source-code package required by distributed components. These artifacts are bound to the same release by size and SHA-256."],
    ["Verificando releases públicas", "Checking public releases"],
    ["Consultando o mesmo catálogo usado pela página de download.", "Checking the same catalog used by the download page."],
    ["SBOM", "SBOM"],
    ["O que foi enviado", "What was shipped"],
    ["O inventário da release descreve os componentes efetivamente distribuídos, em vez de assumir que todo o repositório possui a mesma licença.", "The release inventory describes the components actually distributed instead of assuming that the entire repository has the same license."],
    ["SOURCE COMPLIANCE", "SOURCE COMPLIANCE"],
    ["Código-fonte aplicável", "Applicable source code"],
    ["Quando uma licença de componente exigir disponibilização de fonte, o pacote correspondente aparece junto daquela release. Isso não implica abrir automaticamente o código proprietário do produto OrdaX.", "When a component license requires source availability, the corresponding package appears with that release. This does not automatically open proprietary OrdaX product code."],
    ["Protótipo OrdaX · conformidade vinculada por release.", "OrdaX Prototype · compliance bound per release."],

    ["Privacidade — OrdaX", "Privacy — OrdaX"],
    ["Estado de preparação da política de privacidade do portal OrdaX.", "Readiness status of the OrdaX portal privacy policy."],
    ["PRIVACIDADE · PREPARAÇÃO", "PRIVACY · READINESS"],
    ["A política final ainda não está publicada.", "The final policy has not been published yet."],
    ["Esta página registra o estado técnico atual do protótipo. Ela não é uma política de privacidade final nem declara uma conta pública ativa.", "This page records the current technical state of the prototype. It is not a final privacy policy and does not declare an active public account service."],
    ["Conta pública ainda desativada", "Public accounts are still disabled"],
    ["Login e cadastro permanecem indisponíveis até existir um serviço real de identidade e documentação jurídica final aprovada.", "Sign-in and registration remain unavailable until a real identity service and approved final legal documentation exist."],
    ["BASELINE TÉCNICO", "TECHNICAL BASELINE"],
    ["O portal não precisa fingir uma política para avançar.", "The portal does not need to pretend a policy exists in order to move forward."],
    ["Sem formulário de senha", "No password form"],
    ["O site estático não coleta credenciais enquanto o gateway de identidade não estiver configurado.", "The static site does not collect credentials while the identity gateway is not configured."],
    ["Sem analytics no baseline", "No analytics in the baseline"],
    ["A fonte atual do portal não carrega JavaScript, CSS ou fontes de terceiros para analytics ou publicidade.", "The current portal source does not load third-party JavaScript, CSS, or fonts for analytics or advertising."],
    ["Documentação antes da ativação", "Documentation before activation"],
    ["Versão, data de vigência, identidade do responsável, retenção e demais regras ainda precisam de revisão antes da conta pública ser habilitada.", "Version, effective date, controller identity, retention, and other rules still require review before public accounts are enabled."],
    ["Documento de preparação · não vigente.", "Readiness document · not in force."],

    ["Termos — OrdaX", "Terms — OrdaX"],
    ["Estado de preparação dos termos do portal OrdaX.", "Readiness status of the OrdaX portal terms."],
    ["TERMOS · PREPARAÇÃO", "TERMS · READINESS"],
    ["Os termos finais de conta ainda não estão vigentes.", "The final account terms are not yet in force."],
    ["O portal está preparado para receber termos revisados antes da ativação do cadastro. Nenhum aceite jurídico fictício é solicitado nesta fase.", "The portal is prepared to receive reviewed terms before registration is enabled. No fictitious legal acceptance is requested at this stage."],
    ["Cadastro permanece fechado", "Registration remains closed"],
    ["Os termos finais, sua versão e sua data de vigência precisam ser publicados antes de a conta OrdaX ser habilitada para usuários.", "The final terms, their version, and effective date must be published before OrdaX accounts are enabled for users."],
    ["GATE DE ATIVAÇÃO", "ACTIVATION GATE"],
    ["Conta real só depois de responsabilidades reais.", "Real accounts only after real responsibilities are defined."],
    ["Versão estável", "Stable version"],
    ["O documento final deverá ter uma versão identificável e uma data de vigência.", "The final document must have an identifiable version and an effective date."],
    ["Ciclo da conta", "Account lifecycle"],
    ["Criação, sessão, exportação, exclusão, suporte e revogação precisam ter owners e regras definidos.", "Creation, session, export, deletion, support, and revocation need defined owners and rules."],
    ["Sem checkbox decorativo", "No decorative checkbox"],
    ["O protótipo não apresenta aceite de termos enquanto não existir um documento final aplicável ao fluxo real.", "The prototype does not present terms acceptance until a final document applicable to the real flow exists."],

    ["Explorar a demonstração", "Explore the demo"],
    ["Área de trabalho de demonstração no notebook", "Demo workspace on notebook"],
    ["Conceito de demonstração no telefone", "Demo concept on phone"],
    ["Recomeçar demonstração", "Restart demo"],
    ["Fechar demonstração ampliada", "Close expanded demo"],
    ["Disponibilidade dos modos OrdaX", "OrdaX mode availability"],
    ["A demonstração está indisponível enquanto a fixture pública é atualizada.", "The demo is unavailable while the public fixture is being updated."],
    ["Uma ideia começa aqui", "An idea starts here"],
    ["Um espaço para pensar com calma.\n\nEscreva algo aqui e veja sua ideia aparecer na outra tela.", "A space to think calmly.\n\nWrite something here and watch your idea appear on the other screen."],
    ["Contexto", "Context"],
    ["Boas-vindas.txt", "Welcome.txt"],
    ["Meu projeto.txt", "My project.txt"],
    ["Referências.txt", "References.txt"],
    ["Seu espaço começa com uma ideia.\n\nEsta é uma demonstração interativa do OrdaX. Explore as pastas, escreva uma nota e escolha seu tema. Nada aqui acessa os arquivos do seu dispositivo.", "Your space starts with an idea.\n\nThis is an interactive OrdaX demo. Explore folders, write a note, and choose your theme. Nothing here accesses files on your device."],
    ["Um projeto, muitas possibilidades.\n\n1. Guardar referências\n2. Escrever a primeira ideia\n3. Escolher o próximo passo", "One project, many possibilities.\n\n1. Save references\n2. Write the first idea\n3. Choose the next step"],
    ["Referências de exemplo\n\nLuz natural. Materiais simples. Espaço para criar.\n\nNo OrdaX, a visão é aproximar conteúdo e contexto de trabalho.", "Sample references\n\nNatural light. Simple materials. Space to create.\n\nIn OrdaX, the vision is to bring content and work context closer together."],
    ["Aplicativos principais", "Main applications"],
    ["DEMONSTRAÇÃO", "DEMO"],
    ["Dados de exemplo", "Sample data"],
    ["ESPAÇO CRIATIVO / PROJETO DE EXEMPLO", "CREATIVE SPACE / SAMPLE PROJECT"],
    ["Direção criativa", "Creative direction"],
    ["Projetos que conectam pessoas e futuros.", "Projects that connect people and futures."],
    ["CONCEITO INTERATIVO", "INTERACTIVE CONCEPT"],
    ["Exemplo fictício · IA predefinida · Nenhum modelo está sendo executado.", "Fictional example · Predefined AI · No model is being executed."],
    ["Visão geral", "Overview"],
    ["Ideias", "Ideas"],
    ["em movimento", "in motion"],
    ["para um amanhã", "for a tomorrow"],
    ["mais humano.", "more human."],
    ["DIREÇÃO CRIATIVA · EXEMPLO", "CREATIVE DIRECTION · SAMPLE"],
    ["Brief do projeto", "Project brief"],
    ["Explorar uma nova linguagem visual para a Aurora, conectando tecnologia, natureza e pessoas em uma mesma narrativa.", "Explore a new visual language for Aurora, connecting technology, nature, and people in one narrative."],
    ["Marcos principais", "Key milestones"],
    ["Pesquisa e referências", "Research and references"],
    ["Concluído no exemplo", "Completed in the sample"],
    ["Em andamento", "In progress"],
    ["Validar contraste da paleta", "Validate palette contrast"],
    ["Apresentação conceitual", "Concept presentation"],
    ["Análise de exemplo", "Sample analysis"],
    ["A direção está clara.", "The direction is clear."],
    ["Falta validar.", "Validation is still needed."],
    ["O conceito comunica os pilares do projeto. Antes da entrega, vale revisar o contraste e a legibilidade nas aplicações.", "The concept communicates the project's pillars. Before delivery, review contrast and legibility across applications."],
    ["Pontos de atenção", "Points to review"],
    ["Verificar contraste da paleta", "Check palette contrast"],
    ["Revisar hierarquia tipográfica", "Review typographic hierarchy"],
    ["Validar a mensagem", "Validate the message"],
    ["Uma perspectiva para o projeto.", "A perspective for the project."],
    ["A decisão continua com você.", "The decision remains yours."],
    ["Revisar sugestão ↗", "Review suggestion ↗"],
    ["O contexto vem primeiro.", "Context comes first."],
    ["Uma análise consultiva parte de referências explícitas. Abra os documentos deste exemplo.", "A consultative analysis starts from explicit references. Open the documents in this example."],
    ["Objetivo, público e critérios", "Goal, audience, and criteria"],
    ["Direção visual", "Visual direction"],
    ["Paleta, materiais e tipografia", "Palette, materials, and typography"],
    ["Revisão de entrega", "Delivery review"],
    ["Pendências e critérios de aceite", "Open items and acceptance criteria"],
    ["Objetivo: tornar a Aurora reconhecível e acessível. Público: estúdios independentes. Critério: legibilidade em telas pequenas.", "Goal: make Aurora recognizable and accessible. Audience: independent studios. Criterion: legibility on small screens."],
    ["Direção: mineral, grafite e cobre. Usar espaços generosos e testar contraste antes de fechar a paleta.", "Direction: mineral, graphite, and copper. Use generous spacing and test contrast before finalizing the palette."],
    ["Aceite: confirmar contraste, aprovar duas aplicações e registrar a decisão final. Nenhuma entrega aprovada neste exemplo.", "Acceptance: confirm contrast, approve two applications, and record the final decision. No delivery is approved in this example."],
    ["Selecione uma referência para consultar seu conteúdo.", "Select a reference to view its content."],
    ["ORDA X INTELLIGENCE", "ORDA X INTELLIGENCE"],
    ["Uma perspectiva.", "A perspective."],
    ["Você decide.", "You decide."],
    ["Analise o contexto do projeto e revise a sugestão antes de levá-la ao seu plano.", "Analyze the project context and review the suggestion before adding it to your plan."],
    ["3 referências de exemplo", "3 sample references"],
    ["ANÁLISE ILUSTRATIVA", "ILLUSTRATIVE ANALYSIS"],
    ["CONSULTA DE EXEMPLO", "SAMPLE QUERY"],
    ["A direção está clara. Falta validar.", "The direction is clear. Validation is still needed."],
    ["O que merece atenção antes da entrega?", "What deserves attention before delivery?"],
    ["O brief pede legibilidade, mas a direção visual ainda não registra uma verificação de contraste. Essa é a primeira pendência a revisar.", "The brief calls for legibility, but the visual direction does not yet record a contrast check. That is the first open item to review."],
    ["Explore como o contexto poderia orientar uma resposta consultiva. Esta prévia usa uma resposta predefinida.", "Explore how context could guide a consultative response. This preview uses a predefined response."],
    ["Compare texto, fundo e elementos interativos antes de aprovar as aplicações.", "Compare text, background, and interactive elements before approving the applications."],
    ["Referências: Brief do projeto · Direção visual", "References: Project brief · Visual direction"],
    ["Adicionado ao plano de exemplo ✓", "Added to the sample plan ✓"],
    ["Adicionar ao plano de exemplo", "Add to the sample plan"],
    ["Explorar análise de exemplo →", "Explore sample analysis →"],
    ["MEU ESPAÇO / NOTA PESSOAL", "MY SPACE / PERSONAL NOTE"],
    ["Título da nota no telefone", "Note title on phone"],
    ["Título da nota no notebook", "Note title on notebook"],
    ["Uma ideia, nas duas telas", "One idea, on both screens"],
    ["Texto da nota no telefone", "Note text on phone"],
    ["Texto da nota no notebook", "Note text on notebook"],
    ["Experimentar algo novo hoje", "Try something new today"],
    ["↔ Compartilhado nesta demonstração", "↔ Shared in this demo"],
    ["APARÊNCIA", "APPEARANCE"],
    ["Do seu jeito.", "Your way."],
    ["Uma pequena mudança faz diferença. Escolha a luz do seu espaço.", "A small change makes a difference. Choose the light for your space."],
    ["O tema muda nas duas telas.", "The theme changes on both screens."],
    ["Esta área é uma demonstração local do app principal.", "This area is a local demo of the main app."],
    ["Volte à Home para continuar explorando.", "Return to Home to keep exploring."],
    ["Meu espaço", "My space"],
    ["← Voltar aos arquivos", "← Back to files"],
    ["Documentos", "Documents"],
    ["Projetos", "Projects"],
    ["Alteração no telefone refletida nas duas telas. Simulação local.", "Change on phone reflected on both screens. Local simulation."],
    ["Alteração no notebook refletida nas duas telas. Simulação local.", "Change on notebook reflected on both screens. Local simulation."],
    ["Análise de exemplo disponível. Resposta predefinida, sem inferência real.", "Sample analysis available. Predefined response, with no real inference."],
    ["Sugestão adicionada ao plano fictício do projeto Aurora.", "Suggestion added to the fictional Aurora project plan."],
    ["Demonstração reiniciada. Os dados de exemplo foram restaurados.", "Demo restarted. Sample data has been restored."],
    ["A Home do OrdaX reúne seus apps e espaços de trabalho.", "OrdaX Home brings together your apps and workspaces."],
    ["Projeto Aurora: objetivos, referências e próximos passos de exemplo.", "Aurora project: sample goals, references, and next steps."],
    ["Explore uma análise predefinida. Esta página não executa inferência.", "Explore a predefined analysis. This page does not run inference."],
    ["Consulte as referências fictícias que sustentam a análise.", "Review the fictional references that support the analysis."],
    ["Área 01", "Area 01"],
    ["Seu espaço", "Your space"],
    ["Conta", "Account"],
    ["Organize documentos, imagens, downloads e conteúdo persistente do usuário.", "Organize documents, images, downloads, and persistent user content."],
    ["Organize projetos locais, conexões e continuidade entre dispositivos.", "Organize local projects, connections, and continuity across devices."],
    ["Acesse seus projetos e confira a integração do Studio com este host.", "Access your projects and check Studio integration with this host."],
    ["Seu espaço de escrita", "Your writing space"],
    ["Escrita local, projetos, tarefas e referências disponíveis offline.", "Local writing, projects, tasks, and references available offline."],
    ["Conversa local com a OrdaX Intelligence, sem autoridade implícita para executar ações.", "Local conversation with OrdaX Intelligence, without implicit authority to execute actions."],
    ["Trabalho explícito do Personal OrdaX, com progresso e resultados visíveis.", "Explicit Personal OrdaX work, with visible progress and results."],
    ["Entrega, atualizações, conectividade e recursos desta execução do OrdaX.", "Delivery, updates, connectivity, and resources for this OrdaX run."],
    ["Consultar referências", "Review references"],
    ["☀ Claro", "☀ Light"],
    ["☾ Escuro", "☾ Dark"],
    ["Tudo tem seu lugar.", "Everything has its place."],
    ["Tema alterado nas duas telas.", "Theme changed on both screens."],
    ["NAVEGAÇÃO", "BROWSING"],
    ["CONTINUIDADE", "CONTINUITY"],
    ["ESTADO DO SISTEMA", "SYSTEM STATUS"],
    ["telefone", "phone"],
    ["notebook", "notebook"],
    ["Apps no telefone", "Apps on phone"],
    ["Apps no notebook", "Apps on notebook"],
    ["Seu trabalho", "Your work"],
    ["Navegue, organize referências e conecte pesquisa ao seu trabalho.", "Browse, organize references, and connect research to your work."],
    ["Preferências do OrdaX", "OrdaX preferences"],
    ["Preferências compartilhadas, aparência e rede do OrdaX.", "Shared OrdaX preferences, appearance, and network."],
    ["Identidade, acesso e continuidade segura entre os modos do OrdaX.", "Identity, access, and secure continuity across OrdaX modes."],
    ["Aplicativos OrdaX", "OrdaX applications"],
    ["Descubra aplicativos verificados e solicite instalação pelo lifecycle da plataforma.", "Discover verified apps and request installation through the platform lifecycle."],
    ["Como a Conta OrdaX utiliza e protege dados pessoais.", "How the OrdaX Account uses and protects personal information."],
    ["Política de Privacidade — OrdaX", "Privacy Policy — OrdaX"],
    ["CONTA ORDA X · DOCUMENTO VIGENTE", "ORDA X ACCOUNT · CURRENT DOCUMENT"],
    ["Política de Privacidade", "Privacy Policy"],
    ["Versão:", "Version:"],
    ["Vigência:", "Effective date:"],
    ["1. Responsável e contato", "1. Responsible party and contact"],
    ["7. Direitos e atendimento", "7. Rights and support"],
    ["Contato responsável", "Contact"],
    ["A Conta OrdaX é inicialmente operada por Washington Jesus, pessoa física no Brasil. Para dúvidas, direitos relativos a dados pessoais, correções e pedidos de exclusão, escreva para", "The OrdaX Account is initially operated by Washington Jesus, an individual in Brazil. For questions, personal-data rights, corrections or deletion requests, write to"],
    ["2. Dados e finalidades", "2. Data and purposes"],
    ["No cadastro são tratados e-mail, identificador de conta e credenciais gerenciadas pelo Supabase Auth. Senhas não são exibidas publicamente nem devem ser enviadas ao suporte. O serviço também usa dados de sessão, informações técnicas necessárias à segurança, proteção contra abuso e versão/data do aceite dos documentos.", "Registration processes your email address, account identifier and credentials managed through Supabase Auth. Passwords are not displayed publicly and must not be sent to support. The service also uses session data, technical security information, abuse-prevention data, and the version/date of accepted documents."],
    ["3. Por que usamos esses dados", "3. Why we use this information"],
    ["E-mail e dados de autenticação permitem criar, confirmar e proteger a conta e recuperar o acesso. Cookies técnicos de sessão permitem manter a autenticação. Logs e limites de tentativa auxiliam na prevenção de fraude e incidentes. O tratamento se apoia em hipóteses aplicáveis da LGPD, como execução do serviço, cumprimento de obrigações legais e proteção legítima contra abuso, conforme cada finalidade; o aceite dos Termos não constitui consentimento genérico para qualquer tratamento.", "Email and authentication information are used to create, confirm and protect accounts and restore access. Essential session cookies maintain authentication. Logs and rate limits help prevent fraud and incidents. Processing relies on applicable Brazilian data-protection legal bases, including service performance, compliance with legal duties and legitimate security interests, according to purpose; accepting the Terms does not constitute blanket consent for all processing."],
    ["4. Prestadores de serviços", "4. Service providers"],
    ["São utilizados Supabase para autenticação e infraestrutura de dados, Vercel para hospedagem do portal e Cloudflare Turnstile para proteção contra automação. Esses provedores podem processar dados técnicos e operar infraestrutura fora do Brasil, de acordo com as configurações e contratos aplicáveis. Não vendemos dados pessoais de cadastro a anunciantes.", "We use Supabase for authentication and data infrastructure, Vercel for site hosting and Cloudflare Turnstile for bot prevention. These providers may process technical data and operate infrastructure outside Brazil under their applicable settings and agreements. We do not sell registration data to advertisers."],
    ["5. Cookies e segurança", "5. Cookies and security"],
    ["A conta utiliza cookies essenciais de sessão protegidos por atributos HttpOnly, Secure e SameSite. Cookies de segurança da infraestrutura podem existir separadamente. Não é necessária a autorização de cookies de publicidade para criar uma conta.", "The account uses essential session cookies protected with HttpOnly, Secure and SameSite attributes. Separate security cookies may be issued by infrastructure providers. Advertising-cookie consent is not required to create an account."],
    ["6. Conservação e exclusão", "6. Retention and deletion"],
    ["Os dados de conta são conservados enquanto necessários à prestação do serviço e à manutenção da segurança, observadas obrigações legais aplicáveis. Registros indispensáveis para segurança, comprovação de aceites ou cumprimento legal podem ser conservados por prazo justificado mesmo após o encerramento. Backups seguem ciclos técnicos de descarte. Para solicitar acesso, exportação, correção ou encerramento, utilize os controles disponíveis da conta ou o canal de contato.", "Account data are retained as necessary to operate the service and maintain security, subject to applicable legal duties. Records needed for security, proof of agreement or legal compliance may be retained for a justified period after closure. Backups follow technical deletion cycles. To request access, export, correction or account closure, use the available account controls or contact channel."],
    ["Você pode solicitar informações sobre o tratamento, acesso, correção, exclusão quando aplicável, portabilidade quando cabível e esclarecimentos sobre compartilhamentos, nos termos da LGPD. Pedidos podem exigir confirmação proporcional da identidade para evitar entrega de dados a terceiros. Contato: ordaxos@gmail.com.", "Under Brazilian data-protection law, you may request processing information, access, correction, deletion when applicable, portability when available, and explanations of data sharing. Requests may require proportionate identity verification to prevent disclosure to others. Contact: ordaxos@gmail.com."],
    ["8. Alterações", "8. Changes"],
    ["Mudanças relevantes serão publicadas nesta página com versão e data de vigência atualizadas. O registro de aceite de cadastro fica vinculado à versão aplicável; alterações futuras não modificam retroativamente os registros antigos.", "Material changes will be published on this page with updated version and effective date. Registration acceptance records are linked to the applicable version; later changes do not retroactively alter earlier records."],
    ["Washington Jesus, pessoa física. E-mail de suporte e privacidade:", "Washington Jesus, individual operator. Support and privacy email:"],
    ["Versão 2026.10.09 · vigente desde 2026-10-09.", "Version 2026.10.09 · effective since 2026-10-09."],
    ["Termos de Uso", "Terms of Use"],
    ["Cadastro", "Registration"],
    ["Condições de utilização da Conta OrdaX.", "OrdaX Account terms and conditions."],
    ["Termos de Uso — OrdaX", "Terms of Use — OrdaX"],
    ["1. Operador e âmbito", "1. Operator and scope"],
    ["4. Uso permitido", "4. Permitted use"],
    ["Este serviço de Conta OrdaX é oferecido inicialmente por Washington Jesus, pessoa física, com contato em", "This OrdaX Account service is initially offered by Washington Jesus, an individual, contactable at"],
    [". O uso local do OrdaX OS pode ocorrer sem conta. A conta serve para identificação, sessões e recursos de conta disponibilizados pelo portal; funcionalidades ainda não lançadas não são garantidas.", ". Local use of OrdaX OS is possible without an account. The account provides identity, sessions and account features made available on the website; features not yet released are not guaranteed."],
    ["2. Cadastro e aceite", "2. Registration and acceptance"],
    ["Para criar uma Conta OrdaX, informe um e-mail acessível, escolha uma senha e confirme sua concordância com estes Termos e a leitura da Política de Privacidade na versão apresentada. A confirmação do e-mail pode ser exigida para ativar o acesso. O aceite é feito pelo próprio usuário durante o cadastro e registrado no servidor.", "To create an OrdaX Account, provide an accessible email address, choose a password, and confirm your acceptance of these Terms and acknowledgment of the displayed Privacy Policy. Email verification may be required before access is activated. The user accepts these documents during registration and the server records that acceptance."],
    ["3. Credenciais e segurança", "3. Credentials and security"],
    ["Mantenha sua senha em sigilo e informe possíveis acessos indevidos. Podemos impor limites de tentativas, solicitar confirmação de e-mail e suspender ações que ameacem a segurança, observando critérios proporcionais. Nunca informe códigos de recuperação ou senhas por e-mail ao suporte.", "Keep your password confidential and report suspected unauthorized access. We may rate-limit attempts, require email verification and suspend security-threatening actions using proportionate measures. Never email passwords or recovery codes to support."],
    ["Não tente acessar contas alheias, explorar vulnerabilidades, interferir no funcionamento do serviço, utilizar automação abusiva ou violar direitos de terceiros. O serviço poderá restringir usos ilícitos ou que comprometam a operação.", "Do not access other users' accounts, exploit vulnerabilities, disrupt the service, use abusive automation or infringe the rights of others. Unlawful or disruptive use may be restricted."],
    ["5. Disponibilidade e evolução", "5. Availability and updates"],
    ["O OrdaX pode receber atualizações e melhorias. Recursos experimentais ou em desenvolvimento podem não estar disponíveis para todos. Interrupções pontuais e manutenções poderão ocorrer; comunicaremos mudanças relevantes pelos canais do produto quando possível.", "OrdaX may receive updates and improvements. Experimental or in-development features may not be available to everyone. Temporary interruptions and maintenance may occur; we will communicate material changes through product channels where possible."],
    ["6. Privacidade e terceiros", "6. Privacy and third parties"],
    ["O tratamento de dados pessoais é descrito na", "Personal data processing is described in the"],
    [". A autenticação utiliza infraestrutura de terceiros identificada naquela página. O aceite destes Termos não substitui os direitos previstos na LGPD.", ". Authentication uses third-party infrastructure listed there. Accepting these Terms does not replace rights under Brazilian data-protection law."],
    ["7. Conta e encerramento", "7. Accounts and closure"],
    ["O usuário poderá solicitar acesso aos próprios dados, recuperação ou encerramento da conta pelos canais disponibilizados. O encerramento pode exigir reautenticação e não apaga automaticamente projetos/arquivos armazenados apenas localmente. Certos registros podem ser retidos quando houver obrigação legal ou necessidade legítima justificada.", "Users may request access to their information, account recovery or closure through the available channels. Closure may require reauthentication and does not automatically delete projects or files stored only on the user's device. Certain records may be retained when required by law or justified legitimate interests."],
    ["8. Preços e aplicativos", "8. Pricing and applications"],
    ["Este documento não constitui contratação de planos pagos. Eventuais compras, planos, loja de aplicativos, serviços empresariais ou assinaturas exigirão apresentação das respectivas condições antes da contratação. Não há obrigação de adquirir produto pago para aceitar estes Termos.", "This document does not constitute a paid-plan purchase. Future purchases, plans, app stores, business services or subscriptions will require their own terms before purchase. You do not have to buy a paid product to accept these Terms."],
    ["9. Atualizações e direitos legais", "9. Updates and legal rights"],
    ["A versão aplicável ao cadastro é a exibida pelo serviço e permanece associada ao registro de aceite. Alterações materiais poderão exigir novo aceite quando necessário. Aplicam-se as leis brasileiras e os direitos legalmente assegurados ao consumidor e aos titulares de dados.", "The version applicable to registration is shown by the service and linked to the acceptance record. Material changes may require renewed acceptance when appropriate. Brazilian law and statutory consumer and data-subject rights apply."],
    ["Minha Conta OrdaX: sessão, serviços e acesso ao OrdaX Web.", "My OrdaX Account: session, services and access to OrdaX Web."],
    ["Minha conta — OrdaX", "My account — OrdaX"],
    ["CONTA ORDAX", "ORDAX ACCOUNT"],
    ["Seções da conta", "Account sections"],
    ["Identidade e segurança", "Identity and security"],
    ["Plano e serviços", "Plan and services"],
    ["Seu acesso ao ecossistema OrdaX.", "Your access to the OrdaX ecosystem."],
    ["SEU ESPAÇO", "YOUR SPACE"],
    ["Gerencie sua sessão e acompanhe os serviços da sua Conta OrdaX.", "Manage your session and view your OrdaX Account services."],
    ["ORDAX NO NAVEGADOR", "ORDAX IN YOUR BROWSER"],
    ["Seu próximo espaço de trabalho.", "Your next workspace."],
    ["Acesse o OrdaX Web e continue com os recursos disponíveis para sua conta.", "Access OrdaX Web and continue with the features available for your account."],
    ["IDENTIDADE", "IDENTITY"],
    ["Sua conta, com acesso seguro.", "Your account, with secure access."],
    ["Conexão neste navegador", "Connection in this browser"],
    ["Encerrar esta sessão não exclui sua conta nem os arquivos dos seus dispositivos.", "Signing out of this session does not delete your account or files on your devices."],
    ["ECOSSISTEMA", "ECOSYSTEM"],
    ["PLANOS", "PLANS"],
    ["Uma estrutura para crescer.", "Room to grow."],
    ["Free, Personal, Professional e Team compõem a estrutura de planos OrdaX. Assinaturas pagas ainda não estão disponíveis.", "Free, Personal, Professional and Team make up the OrdaX plan structure. Paid subscriptions are not available yet."],
    ["Seu plano e seus limites serão exibidos quando o serviço da conta estiver disponível.", "Your plan and limits will appear when the account service is available."],
    ["ARMAZENAMENTO", "STORAGE"],
    ["Seus arquivos, seu controle.", "Your files, your control."],
    ["O armazenamento na nuvem está em preparação. Seus arquivos locais continuam nos seus dispositivos.", "Cloud storage is being prepared. Your local files stay on your devices."],
    ["Não há uso ou capacidade de armazenamento verificados para exibir nesta página.", "There is no verified storage usage or capacity to display on this page."],
    ["DISPOSITIVOS", "DEVICES"],
    ["Conexões com permissão.", "Connections with permission."],
    ["Dispositivos e conexões de IA terão controles próprios. Entrar na conta não autoriza acesso aos seus arquivos ou equipamentos.", "Devices and AI connections will have their own controls. Signing in does not authorize access to your files or equipment."],
    ["O gerenciamento de dispositivos ainda não está disponível neste portal.", "Device management is not available in this portal yet."],
    ["Uma conta. Seu espaço de trabalho.", "One account. Your workspace."],
    ["Informações do site", "Website information"],
    ["Acesso ao OrdaX Web pela sua Conta OrdaX.", "Access to OrdaX Web through your OrdaX Account."],
    ["OrdaX Web — acessar", "OrdaX Web — access"],
    ["ORDAX WEB", "ORDAX WEB"],
    ["Seu sistema.", "Your system."],
    ["Um novo ponto de acesso.", "A new point of access."],
    ["Entre no seu espaço OrdaX pelo navegador, com a mesma identidade e os recursos disponíveis para sua conta.", "Enter your OrdaX workspace in your browser with the same identity and the features available for your account."],
    ["Uma identidade", "One identity"],
    ["A mesma Conta OrdaX, sem um cadastro separado para o Web.", "The same OrdaX Account, without a separate Web registration."],
    ["Recursos do seu espaço", "Your workspace features"],
    ["Cada serviço mantém suas permissões e sua disponibilidade.", "Each service keeps its own permissions and availability."],
    ["Trabalho conectado", "Connected work"],
    ["Operações em arquivos locais exigem um dispositivo autorizado e online.", "Operations on local files require an authorized online device."],
    ["SEU ACESSO", "YOUR ACCESS"],
    ["Abrir OrdaX Web", "Open OrdaX Web"],
    ["Verificando disponibilidade", "Checking availability"],
    ["Consultando sua sessão e o acesso ao OrdaX Web.", "Checking your session and access to OrdaX Web."],
    ["Abrir meu espaço", "Open my workspace"],
    ["Acesso ao Web não dá controle automático sobre seus dispositivos.", "Web access does not automatically grant control over your devices."],
    ["Ir para Minha conta", "Go to My account"],
    ["Minha Conta OrdaX: identidade, segurança, planos, dispositivos e acesso Web.","My OrdaX Account: identity, security, plans, devices, and Web access."],
    ["SUA CONTA","YOUR ACCOUNT"],
    ["SEU ESPAÇO ORDAX","YOUR ORDAX SPACE"],
    ["Buscar na conta","Search your account"],
    ["Plano","Plan"],
    ["Sua experiência. Em todos os lugares.","Your experience. Everywhere."],
    ["Buscar configurações, dispositivos, integrações...","Search settings, devices, integrations..."],
    ["Plano e assinatura","Plan and subscription"],
    ["Segurança","Security"],
    ["Dispositivos e sessões","Devices and sessions"],
    ["Armazenamento e sincronização","Storage and synchronization"],
    ["Aplicativos e integrações","Apps and integrations"],
    ["Preferências","Preferences"],
    ["Atividade e notificações","Activity and notifications"],
    ["Atividade","Activity"],
    ["Pagamento e faturamento","Payment and billing"],
    ["Dados e privacidade","Data and privacy"],
    ["SUPORTE","SUPPORT"],
    ["Ajuda e suporte","Help and support"],
    ["Conta, serviços e preferências. Tudo no seu espaço.","Account, services, and preferences. All in your workspace."],
    ["← Visão geral","← Overview"],
    ["IDENTIDADE ORDAX","ORDAX IDENTITY"],
    ["Seu espaço começa com você.","Your workspace starts with you."],
    ["Uma conta para o seu ecossistema.","One account for your ecosystem."],
    ["Seu perfil é apresentado a partir da sessão confirmada. Edição de nome e foto ainda não está disponível no portal.","Your profile reflects the verified session. Name and photo editing are not yet available in this portal."],
    ["Entre para acessar os dados confirmados da sua conta.","Sign in to access verified information about your account."],
    ["Nenhum dado pessoal será exibido até que sua sessão possa ser confirmada.","No personal information will be shown until your session can be verified."],
    ["Conheça a estrutura de planos OrdaX.","Explore the OrdaX plan structure."],
    ["Assinaturas pagas ainda não estão disponíveis.","Paid subscriptions are not yet available."],
    ["O arquivo inclui dados pessoais e deve ser guardado com segurança.", "This file contains personal data and must be stored securely."],
    ["A cópia contém dados pessoais. O transporte admite até 2 MiB; arquivos maiores exigem outra forma de exportação.", "This copy contains personal data. Transport supports up to 2 MiB; larger exports require another delivery method."],
    ["Preparando cópia privada dos seus dados.", "Preparing a private copy of your data."],
    ["Arquivo preparado. Verifique o download no navegador e guarde-o com segurança.", "File prepared. Check your browser downloads and store it securely."],
    ["ordax-conta-dados-", "ordax-account-data-"],
    ["Não foi possível gerar uma exportação confirmada. Tente novamente.", "The verified export could not be generated. Try again."],
    ["Informe um nome válido de até 120 caracteres.", "Enter a valid name of up to 120 characters."],
    ["Salvando nome de exibição", "Saving display name"],
    ["Nome de exibição atualizado e confirmado.", "Display name updated and verified."],
    ["Não foi possível confirmar a alteração. Verifique sua sessão e tente novamente.", "The change could not be verified. Check your session and try again."],
    ["Somente o nome de exibição pode ser alterado aqui.", "Only your display name can be changed here."],
    ["A edição do perfil aguarda ativação do serviço oficial.", "Profile editing awaits activation of the official service."],
    ["Salvar nome de exibição", "Save display name"],
    ["Consultando assinatura", "Checking subscription"],
    ["Nenhuma assinatura confirmada no registro", "No verified subscription on record"],
    ["Assinatura indisponível", "Subscription unavailable"],
    ["Vigência não confirmada", "Subscription period not verified"],
    ["Em avaliação", "Trial period"],
    ["Ativa", "Active"],
    ["Pagamento pendente", "Payment pending"],
    ["Pagamento não confirmado", "Payment not verified"],
    ["Cancelada", "Canceled"],
    ["Incompleta", "Incomplete"],
    ["Expirada", "Expired"],
    ["Cancelamento agendado", "Cancellation scheduled"],
    ["Situação", "Status"],
    ["Fim do período confirmado", "Verified period end"],
    ["Vigência", "Period"],
    ["OrdaX Free", "OrdaX Free"],
    ["OrdaX Personal", "OrdaX Personal"],
    ["OrdaX Professional", "OrdaX Professional"],
    ["OrdaX Team", "OrdaX Team"],
    ["Seu plano e seus limites precisam ser confirmados pelo serviço da conta. Nenhum plano é atribuído por esta página.","Your plan and limits must be verified by the account service. This page does not assign a plan."],
    ["Revise sua sessão e os métodos de acesso.","Review your session and sign-in methods."],
    ["Sessão","Session"],
    ["Sessão neste navegador","Session in this browser"],
    ["Verificar sessão","Check session"],
    ["Autenticação em duas etapas","Two-factor authentication"],
    ["Sem informação confirmada","No verified information"],
    ["Passkeys e métodos de entrada","Passkeys and sign-in methods"],
    ["Indisponíveis no portal","Unavailable in this portal"],
    ["Recuperação de acesso segue o serviço oficial de identidade. A página de recuperação informa sua disponibilidade.","Account recovery uses the official identity service. The recovery page reports its availability."],
    ["Computadores e celulares vinculados à sua conta.","Computers and phones linked to your account."],
    ["Entre na sua Conta OrdaX","Sign in to your OrdaX Account"],
    ["A lista de computadores e suas autorizações só fica disponível depois que você entrar. Nenhum dispositivo foi consultado ou presumido.","The computer list and its authorizations are available only after you sign in. No device was queried or presumed."],
    ["Entrar na conta","Sign in to account"],
    ["Não há um catálogo de dispositivos disponível neste portal.","A device catalog is not available in this portal."],
    ["Estar logado não autoriza controle remoto. Vínculos, permissões e revogação pertencem ao serviço de dispositivos.","Signing in does not authorize remote control. Links, permissions, and revocation are managed by the device service."],
    ["Seus arquivos e a continuidade entre dispositivos.","Your files and continuity across devices."],
    ["Uso e limite da nuvem","Cloud usage and capacity"],
    ["Sincronização e backup","Synchronization and backup"],
    ["Seus arquivos locais permanecem nos seus dispositivos. Pausar a sincronização e gerenciar cópias exigem o serviço autorizado do sistema.","Your local files remain on your devices. Pausing synchronization and managing copies require the authorized system service."],
    ["Controle as conexões com seu espaço OrdaX.","Manage connections to your OrdaX workspace."],
    ["O catálogo de aplicativos e as conexões de IA ainda não estão disponíveis nesta área da conta.","The app catalog and AI connections are not yet available in this account area."],
    ["O Studio e o plugin usam as permissões do OrdaX. Uma conexão não concede acesso automático a todos os arquivos e dispositivos.","Studio and the plugin use OrdaX permissions. A connection does not automatically grant access to all files and devices."],
    ["Conhecer o acesso Web","Explore Web access"],
    ["Personalize a apresentação deste portal.","Customize this portal's presentation."],
    ["Idioma da interface","Interface language"],
    ["A escolha fica neste navegador.","Your choice stays in this browser."],
    ["Identidade visual","Visual identity"],
    ["Meia-noite · OrdaX","Midnight · OrdaX"],
    ["Preferências do sistema, acessibilidade e notificações são gerenciadas pelo OrdaX. O idioma deste portal não altera a configuração dos seus dispositivos.","System preferences, accessibility, and notifications are managed by OrdaX. This portal's language does not change your device settings."],
    ["Acompanhe eventos confirmados da sua conta.","Follow verified account events."],
    ["O histórico de acessos e as notificações da conta ainda não estão disponíveis no portal.","Sign-in history and account notifications are not yet available in this portal."],
    ["Nenhum evento, alerta ou atividade é inferido do histórico deste navegador.","No event, alert, or activity is inferred from this browser's history."],
    ["Assinaturas, cobranças e documentos.","Subscriptions, charges, and documents."],
    ["Assinaturas pagas","Paid subscriptions"],
    ["Indisponíveis","Unavailable"],
    ["Preços e limites comerciais","Prices and commercial limits"],
    ["Em definição","Being defined"],
    ["Não há cobrança, cartão cadastrado ou renovação confirmada para mostrar. Métodos de pagamento, recibos e notas fiscais dependerão do serviço de faturamento.","No verified charge, saved card, or renewal is available to display. Payment methods, receipts, and invoices require the billing service."],
    ["Entenda e gerencie os dados da sua conta.","Understand and manage your account data."],
    ["Exportar dados da conta","Export account data"],
    ["Indisponível no portal","Unavailable in this portal"],
    ["Excluir conta","Delete account"],
    ["Exportação e exclusão precisam de autenticação, confirmação e autorização do serviço responsável. Encerrar uma sessão não exclui sua conta nem arquivos locais.","Export and deletion require authentication, confirmation, and authorization by the responsible service. Ending a session does not delete your account or local files."],
    ["Seu próximo ponto de acesso ao sistema.","Your next point of access to the system."],
    ["A mesma identidade OrdaX, com recursos e permissões do seu espaço.","The same OrdaX identity, with your workspace's features and permissions."],
    ["A página de acesso verifica a sessão e informa a disponibilidade do sistema Web. Arquivos locais exigem um dispositivo autorizado e online.","The entry page verifies your session and reports Web availability. Local files require an authorized online device."],
    ["Encontre informações para continuar.","Find information to continue."],
    ["Downloads e preparação do OrdaX","OrdaX downloads and setup"],
    ["Licenças e conformidade","Licenses and compliance"],
    ["Conhecer o ecossistema OrdaX","Explore the OrdaX ecosystem"],
    ["Atendimento e canais de contato serão exibidos quando estiverem disponíveis.","Support and contact channels will be shown when available."],
    ["Nenhuma seção encontrada","No section found"],
    ["Tente buscar por plano, segurança, dispositivos ou privacidade.","Try searching for plans, security, devices, or privacy."],
    ["Mais","More"],
    ["Dados, assinatura, pagamentos e consumo em um só lugar.", "Your data, subscription, payments and usage in one place."],
    ["Seus dados, planos e consumo.", "Your data, plans and usage."],
    ["GERENCIAR CONTA", "MANAGE ACCOUNT"],
    ["Resumo", "Overview"],
    ["Dados pessoais", "Personal information"],
    ["Consumo e limites", "Usage and limits"],
    ["Pagamentos e faturas", "Payments and invoices"],
    ["Segurança e acesso", "Security and access"],
    ["Integrações autorizadas", "Authorized integrations"],
    ["Preferências da conta", "Account preferences"],
    ["Atividade da conta", "Account activity"],
    ["AJUDA", "HELP"],
    ["Seu perfil, suas escolhas.", "Your profile, your choices."],
    ["Gerencie seus dados e a proteção da sua conta em um único lugar.", "Manage your details and account security in one place."],
    ["Consulte os planos disponíveis e a situação da sua assinatura.", "View available plans and your subscription status."],
    ["Métodos de pagamento, cobranças e documentos da conta.", "Payment methods, charges and account documents."],
    ["Acompanhe os recursos associados à sua conta.", "Track resources linked to your account."],
    ["Uso de IA", "AI usage"],
    ["Não disponível", "Unavailable"],
    ["Não verificado", "Not verified"],
    ["APIs e serviços", "APIs and services"],
    ["Os consumos, quotas, créditos e limites são mostrados somente quando confirmados pelos serviços responsáveis. Este portal não estima nem simula métricas.", "Usage, quotas, credits and limits are shown only when verified by the responsible services. This portal does not estimate or simulate metrics."],
    ["Identidade e informações cadastrais.", "Identity and registration details."],
    ["Seu e-mail pode ser consultado na sessão autenticada. A edição de nome, foto e outros dados exige o serviço oficial de perfil, ainda não disponível nesta página.", "Your email can be viewed in the authenticated session. Editing your name, photo or other details requires the official profile service, which is not yet available on this page."],
    ["Consultar sessão verificada", "View verified session"],
    ["Atalhos da Minha Conta", "My Account shortcuts"],
    ["Assinatura", "Subscription"],
    ["Consumo", "Usage"],
    ["O gerenciamento das conexões autorizadas ainda não está disponível nesta área da conta.", "Managing authorized connections is not yet available in this account area."],
    ["MINHA CONTA", "MY ACCOUNT"],
    ["CENTRAL DA CONTA", "ACCOUNT CENTER"],
    ["ASSINATURA", "SUBSCRIPTION"],
    ["SUA ASSINATURA ORDAX", "YOUR ORDAX SUBSCRIPTION"],
    ["Sua conta", "Your account"],
    ["Conta autenticada", "Authenticated account"],
    ["Sessão verificada", "Verified session"],
    ["Esta consulta confirma apenas a sessão atual. Não lista outros dispositivos.", "This check only confirms the current session. It does not list other devices."],
    ["Para encerrar esta sessão, abra seu perfil no cabeçalho e escolha Sair da conta.", "To end this session, open your profile in the header and choose Sign out of account."],
    ["Recursos pendentes", "Pending features"],
    ["Conexão parcial", "Partial connection"],
    ["Verificado", "Verified"],
    ["O serviço de notificações ainda não está conectado.", "The notification service is not connected yet."],
    ["As notificações serão exibidas quando o serviço oficial estiver disponível.", "Notifications will appear when the official service is available."],
    ["A seção Plano e assinatura reunirá seu plano e seus benefícios quando o serviço oficial estiver disponível.", "Plan and subscription will bring together your plan and benefits when the official service is available."],
    ["Os filtros da seção Consumo e limites já estão disponíveis para avaliação. Os valores dependem do serviço oficial de medição de uso.", "Filters in Usage and limits are available for evaluation. Values depend on the official usage metering service."],
    ["Segurança e acesso confirma a sessão deste navegador. Senha, verificação em duas etapas e lista de dispositivos aguardam serviços públicos específicos.", "Security and access confirms this browser session. Password, two-step verification and device list await specific public services."],
    ["Alguns recursos desta seção ainda dependem de serviços públicos OrdaX. Assinatura, pagamentos e consumo não são presumidos.", "Some features in this section still depend on OrdaX public services. Subscription, payments and usage are not assumed."],
    ["Sua identidade e seus serviços.", "Your identity and your services."],
    ["A sessão usa o serviço oficial de identidade. Perfil completo, assinatura e consumo aguardam suas integrações.", "The session uses the official identity service. Full profile, subscription and usage await their integrations."],
    ["A sessão atual não identifica todos os dispositivos. A lista depende do serviço público de dispositivos OrdaX.", "The current session does not identify all devices. The list depends on the OrdaX public device service."],
    ["Sua identidade OrdaX", "Your OrdaX identity"],
    ["Uma conta. Todos os seus mundos.", "One account. All your worlds."],
    ["Uma identidade para todo o seu universo.", "One identity for your entire universe."],
    ["Uma identidade em todo o ecossistema OrdaX.", "One identity across the OrdaX ecosystem."],
    ["Sua identidade, assinatura e recursos.", "Your identity, subscription and resources."],
    ["Sua identidade, assinatura e recursos em um só lugar.", "Your identity, subscription and resources in one place."],
    ["Tudo em um só lugar.", "All in one place."],
    ["Paisagem OrdaX com montanhas e um planeta luminoso", "OrdaX landscape with mountains and a luminous planet"],
    ["Montanhas sob um planeta azul", "Mountains beneath a blue planet"],
    ["Universo OrdaX", "OrdaX universe"],
    ["Símbolo OrdaX", "OrdaX symbol"],
    ["Expandir menu", "Expand menu"],
    ["Recolher menu", "Collapse menu"],
    ["Menu da conta", "Account menu"],
    ["Navegação móvel", "Mobile navigation"],
    ["Mais opções", "More options"],
    ["Precisa de ajuda?", "Need help?"],
    ["Notificações", "Notifications"],
    ["Ajuda", "Help"],
    ["Seu perfil e suas informações cadastrais.", "Your profile and registration information."],
    ["Seu plano, benefícios e opções de assinatura.", "Your plan, benefits and subscription options."],
    ["Acompanhe seus recursos em todo o ecossistema OrdaX.", "Track your resources across the OrdaX ecosystem."],
    ["Métodos de pagamento, cobranças e documentos fiscais.", "Payment methods, charges and tax documents."],
    ["Proteja sua identidade e controle o acesso à sua conta.", "Protect your identity and control access to your account."],
    ["Dispositivos e sessões vinculados à sua conta.", "Devices and sessions linked to your account."],
    ["Seus dados, suas escolhas. Você está no controle.", "Your data, your choices. You are in control."],
    ["Personalize a experiência da sua conta.", "Customize your account experience."],
    ["Histórico de acesso e alterações importantes.", "Sign-in history and important changes."],
    ["Encontre respostas e cuide da sua experiência OrdaX.", "Find answers and manage your OrdaX experience."],
    ["Seu plano", "Your plan"],
    ["Seu plano e seus benefícios", "Your plan and benefits"],
    ["ficam disponíveis aqui.", "will be available here."],
    ["Ver perfil", "View profile"],
    ["Membro desde", "Member since"],
    ["Último login registrado", "Last recorded sign-in"],
    ["Aguardando conexão", "Awaiting connection"],
    ["Status da conta", "Account status"],
    ["Não conectada", "Not connected"],
    ["Não conectado", "Not connected"],
    ["Conectado", "Connected"],
    ["Ativo", "Active"],
    ["Aguardando serviço", "Awaiting service"],
    ["Consumo de recursos", "Resource usage"],
    ["Ver consumo", "View usage"],
    ["Faturamento", "Billing"],
    ["Ver faturamento", "View billing"],
    ["Próxima cobrança", "Next charge"],
    ["Sua segurança", "Your security"],
    ["Ver segurança", "View security"],
    ["Mantenha sua identidade protegida", "Keep your identity protected"],
    ["em todos os seus dispositivos.", "across all your devices."],
    ["Todo o controle, em um lugar.", "All your controls in one place."],
    ["Seu próximo passo é conectar sua conta.", "Your next step is to connect your account."],
    ["Perfil, assinatura e consumo serão exibidos quando os serviços OrdaX estiverem integrados.", "Your profile, subscription and usage will appear when OrdaX services are integrated."],
    ["O seu universo está pronto", "Your universe is ready"],
    ["Encontre uma área da sua conta.", "Find an area of your account."],
    ["O que você está procurando?", "What are you looking for?"],
    ["Nenhuma área encontrada.", "No area found."],
    ["Nenhuma notificação disponível", "No notifications available"],
    ["Conta não conectada", "Account not connected"],
    ["Suas notificações aparecerão quando a conta estiver conectada.", "Your notifications will appear when your account is connected."],
    ["Seu perfil e sua sessão aparecerão aqui após a integração com os serviços OrdaX.", "Your profile and session will appear here after integration with OrdaX services."],
    ["Os serviços de identidade ainda não estão conectados.", "Identity services are not connected yet."],
    ["Os serviços da conta ainda não estão conectados. Nenhuma informação de assinatura, pagamento ou consumo está disponível.", "Account services are not connected yet. Subscription, payment and usage information is unavailable."],
    ["Identidade e conta OrdaX", "OrdaX identity and account"],
    ["Identidade OrdaX", "OrdaX identity"],
    ["Direitos e assinaturas OrdaX", "OrdaX entitlements and subscriptions"],
    ["Medição de uso OrdaX", "OrdaX usage metering"],
    ["Faturamento OrdaX", "OrdaX billing"],
    ["Sessões e dispositivos OrdaX", "OrdaX sessions and devices"],
    ["Privacidade OrdaX", "OrdaX privacy"],
    ["Auditoria da conta OrdaX", "OrdaX account audit"],
    ["Prontidão da integração", "Integration readiness"],
    ["FONTE OFICIAL DESTA SEÇÃO", "OFFICIAL SOURCE FOR THIS SECTION"],
    ["Perfil autenticado", "Authenticated profile"],
    ["Resumo do plano", "Plan summary"],
    ["Indicadores de consumo", "Usage indicators"],
    ["Leitura do perfil", "Profile access"],
    ["Edição de dados cadastrais", "Registration information editing"],
    ["Foto de perfil", "Profile photo"],
    ["Plano contratado", "Subscribed plan"],
    ["Catálogo oficial de planos", "Official plan catalog"],
    ["Alteração e cancelamento", "Changes and cancellation"],
    ["Créditos de IA", "AI credits"],
    ["Chamadas de API", "API calls"],
    ["Histórico por período", "History by period"],
    ["Métodos de pagamento", "Payment methods"],
    ["Faturas e recibos", "Invoices and receipts"],
    ["Dados fiscais", "Tax information"],
    ["Eventos de acesso", "Sign-in events"],
    ["Sessões ativas", "Active sessions"],
    ["Dispositivos OrdaX OS", "OrdaX OS devices"],
    ["Encerramento remoto", "Remote sign-out"],
    ["Exportação de dados", "Data export"],
    ["Consentimentos", "Consents"],
    ["Exclusão da conta", "Account deletion"],
    ["Alterações de conta", "Account changes"],
    ["Filtros por período", "Period filters"],
    ["Disponível após conectar a conta", "Available after connecting your account"],
    ["Seu perfil", "Your profile"],
    ["Sua imagem no OrdaX Web e OS.", "Your photo in OrdaX Web and OS."],
    ["Alterar foto", "Change photo"],
    ["Nome completo", "Full name"],
    ["Seu nome", "Your name"],
    ["Nome de exibição", "Display name"],
    ["Como você gostaria de ser chamado", "What would you like to be called?"],
    ["Seu e-mail", "Your email"],
    ["Telefone", "Phone"],
    ["Seu telefone", "Your phone number"],
    ["País ou região", "Country or region"],
    ["Documento fiscal", "Tax document"],
    ["Seus dados pessoais permanecem protegidos.", "Your personal information remains protected."],
    ["Salvar alterações", "Save changes"],
    ["Seu universo de possibilidades.", "Your universe of possibilities."],
    ["Informações de plano, benefícios e renovação", "Plan information, benefits and renewals"],
    ["estarão reunidas aqui.", "will be gathered here."],
    ["Informações de plano, benefícios e renovação estarão reunidas aqui.", "Plan information, benefits and renewals will be gathered here."],
    ["Plano não disponível", "Plan unavailable"],
    ["Detalhes da assinatura", "Subscription details"],
    ["Sem plano ou cobrança presumidos.", "No assumed plan or charges."],
    ["Ciclo de cobrança", "Billing cycle"],
    ["Próxima renovação", "Next renewal"],
    ["Valor da assinatura", "Subscription price"],
    ["Alterar plano", "Change plan"],
    ["Cancelar assinatura", "Cancel subscription"],
    ["Catálogo de planos não conectado", "Plan catalog not connected"],
    ["A comparação de planos, preços e limites será exibida a partir do catálogo oficial OrdaX.", "Plan, price and limit comparisons will use the official OrdaX catalog."],
    ["Período de consumo", "Usage period"],
    ["Últimos 7 dias", "Last 7 days"],
    ["Últimos 30 dias", "Last 30 days"],
    ["Este ano", "This year"],
    ["Uso e limite indisponíveis", "Usage and limit unavailable"],
    ["Utilização", "Usage"],
    ["Sem dados conectados", "No connected data"],
    ["Exportar", "Export"],
    ["Os filtros alteram o período de consulta. Nenhuma métrica é estimada sem dados oficiais.", "Filters change the query period. No metric is estimated without official data."],
    ["Valor e data não disponíveis", "Amount and date unavailable"],
    ["Método de pagamento", "Payment method"],
    ["Nenhum método disponível para consulta.", "No payment method available to view."],
    ["Adicionar método", "Add method"],
    ["Histórico de faturamento", "Billing history"],
    ["Baixar faturas", "Download invoices"],
    ["Documento", "Document"],
    ["Data", "Date"],
    ["Valor", "Amount"],
    ["Nenhuma fatura disponível", "No invoices available"],
    ["Faturas, recibos e histórico de cobranças aparecerão após a conexão com o faturamento.", "Invoices, receipts and charge history will appear after billing is connected."],
    ["Nome ou razão social", "Personal or company name"],
    ["CPF ou CNPJ", "Brazilian individual or company tax ID"],
    ["Endereço de faturamento", "Billing address"],
    ["E-mail de faturamento", "Billing email"],
    ["Salvar dados fiscais", "Save tax information"],
    ["Senha de acesso", "Account password"],
    ["Altere a senha que protege sua conta.", "Change the password that protects your account."],
    ["Alterar senha", "Change password"],
    ["Uma camada extra de proteção para sua identidade.", "An extra layer of protection for your identity."],
    ["Status não disponível", "Status unavailable"],
    ["Configurar", "Configure"],
    ["Recuperação da conta", "Account recovery"],
    ["Gerencie o e-mail de recuperação da sua conta.", "Manage your account recovery email."],
    ["Gerenciar", "Manage"],
    ["Histórico de acesso", "Sign-in history"],
    ["Histórico de segurança não disponível", "Security history unavailable"],
    ["Os eventos de acesso serão consultados pelo serviço de identidade OrdaX.", "Sign-in events will be retrieved from the OrdaX identity service."],
    ["Dispositivos autorizados", "Authorized devices"],
    ["OrdaX OS, Web e dispositivos móveis.", "OrdaX OS, Web and mobile devices."],
    ["Encerrar outras sessões", "Sign out of other sessions"],
    ["Nenhuma sessão disponível para consulta", "No sessions available to view"],
    ["Não é possível identificar dispositivos conectados antes da integração com os serviços de autenticação.", "Connected devices cannot be identified before authentication services are integrated."],
    ["Privacidade e consentimentos", "Privacy and consent"],
    ["Dados essenciais", "Essential data"],
    ["Dados necessários para o funcionamento e a segurança da conta.", "Data required for account operation and security."],
    ["Análise de uso", "Usage analysis"],
    ["Consentimento para informações que ajudam a melhorar o OrdaX.", "Consent to information that helps improve OrdaX."],
    ["Comunicações personalizadas", "Personalized communications"],
    ["Preferências de comunicação vinculadas à sua identidade.", "Communication preferences linked to your identity."],
    ["Exportar meus dados", "Export my data"],
    ["Uma cópia das suas informações pessoais e do histórico da conta.", "A copy of your personal information and account history."],
    ["Solicitar exportação", "Request export"],
    ["A exclusão permanente requer autenticação e confirmação da sua identidade.", "Permanent deletion requires authentication and identity confirmation."],
    ["Excluir minha conta", "Delete my account"],
    ["Prévia de preferências nesta sessão. Alterações não são salvas na conta.", "Preferences preview in this session. Changes are not saved to your account."],
    ["Idioma e região", "Language and region"],
    ["Idioma preferido para sua conta, quando o serviço estiver conectado.", "Your preferred account language when the service is connected."],
    ["Idioma preferido", "Preferred language"],
    ["A aparência permanece local; o idioma pode ser salvo na sua conta.", "Appearance remains local; language can be saved to your account."],
    ["Altere o idioma aqui e salve-o na conta para usar em outros dispositivos.", "Change the language here and save it to your account to use it on other devices."],
    ["Idioma sincronizado com sua conta.", "Language synced with your account."],
    ["Escolha local: salve para sincronizar entre dispositivos.", "Local choice: save to sync across devices."],
    ["Entre na Conta OrdaX para sincronizar. O idioma deste navegador continua disponível.", "Sign in to your OrdaX Account to sync. This browser's language remains available."],
    ["Salvar idioma na conta", "Save language to account"],
    ["Salvando idioma da conta.", "Saving account language."],
    ["Idioma salvo e confirmado.", "Language saved and verified."],
    ["Não foi possível confirmar o idioma. Tente novamente.", "The language change could not be verified. Try again."],
    ["Aparência", "Appearance"],
    ["Identidade visual OrdaX.", "OrdaX visual identity."],
    ["Escuro", "Dark"],
    ["Notificações e comunicações", "Notifications and communications"],
    ["Você pode registrar preferências opcionais. Nenhum envio é ativado por esta escolha.", "You can record optional preferences. This choice does not activate message delivery."],
    ["Alertas essenciais pertencem ao serviço de identidade e não podem ser desativados aqui.", "Essential alerts belong to the identity service and cannot be disabled here."],
    ["Resumos opcionais de produtos e consumo, quando o canal oficial estiver disponível.", "Optional product and usage summaries, when the official channel becomes available."],
    ["Novidades opcionais do ecossistema, quando o serviço de envio estiver disponível.", "Optional ecosystem news, when the delivery service becomes available."],
    ["Preferência registrada", "Preference recorded"],
    ["Escolhas registradas na Conta. Entrega de mensagens ainda indisponível.", "Choices recorded in your Account. Message delivery is not available yet."],
    ["Nenhuma preferência opcional confirmada. Envio ainda indisponível.", "No optional preferences confirmed. Delivery is not available yet."],
    ["Salvar preferências de comunicação", "Save communication preferences"],
    ["Registrando preferências opcionais.", "Recording optional preferences."],
    ["Preferências registradas. O serviço de envio ainda não está disponível.", "Preferences recorded. The delivery service is not available yet."],
    ["Não foi possível confirmar as preferências. Tente novamente.", "Could not confirm the preferences. Try again."],
    ["Segurança da conta", "Account security"],
    ["Alertas de acesso e alterações importantes.", "Alerts about sign-ins and important changes."],
    ["Consumo e assinatura", "Usage and subscription"],
    ["Atualizações de recursos, limites e faturamento.", "Updates on resources, limits and billing."],
    ["Novidades OrdaX", "OrdaX news"],
    ["Lançamentos e novidades do ecossistema.", "Ecosystem releases and news."],
    ["Prévia local · não persistida", "Local preview · not persisted"],
    ["Restaurar prévia", "Reset preview"],
    ["Histórico da conta", "Account history"],
    ["Período de atividade", "Activity period"],
    ["Nenhuma atividade disponível", "No activity available"],
    ["Como podemos ajudar?", "How can we help?"],
    ["Busque por assinatura, segurança, faturas...", "Search subscriptions, security, invoices..."],
    ["Buscar ajuda", "Search help"],
    ["Perguntas frequentes", "Frequently asked questions"],
    ["Nenhuma resposta encontrada. Tente outro termo.", "No answer found. Try another term."],
    ["Precisa de uma ajuda a mais?", "Need more help?"],
    ["Atendimento dedicado à sua conta OrdaX.", "Support for your OrdaX account."],
    ["Falar com o suporte", "Contact support"],
    ["Atendimento não conectado", "Support not connected"],
    ["O canal oficial de suporte ainda não foi configurado. Nenhuma solicitação foi enviada.", "The official support channel has not been configured yet. No request was sent."],
    ["Entendi", "Understood"],
    ["Onde encontro meu plano e minha assinatura?", "Where can I find my plan and subscription?"],
    ["A seção Plano e assinatura reúne o plano contratado, os benefícios e as opções de alteração. Essas informações dependem da conexão com o serviço de assinatura OrdaX.", "The Plan and subscription section brings together your subscribed plan, benefits and change options. This information requires a connection to the OrdaX subscription service."],
    ["Como acompanho meu consumo de IA?", "How can I track my AI usage?"],
    ["Na seção Consumo e limites, você pode filtrar o período e consultar inteligência artificial, armazenamento e APIs. Sem uma conexão com os serviços, nenhum valor é estimado ou inventado.", "In Usage and limits, you can filter the period and view AI, storage and APIs. Without connected services, no values are estimated or invented."],
    ["Como acesso minhas faturas?", "How can I access my invoices?"],
    ["Pagamentos e faturas reúne documentos fiscais e cobranças. Faturas e recibos poderão ser baixados quando o serviço de faturamento estiver integrado.", "Payments and invoices brings together tax documents and charges. Invoices and receipts can be downloaded when the billing service is integrated."],
    ["Como protejo minha conta?", "How can I protect my account?"],
    ["Em Segurança e acesso você encontra os controles de senha e verificação em duas etapas. Meus dispositivos permite consultar sessões autorizadas quando os serviços de identidade estiverem disponíveis.", "Security and access contains password and two-step verification controls. My devices lets you view authorized sessions when identity services are available."],
    ["Posso exportar ou excluir meus dados?", "Can I export or delete my data?"],
    ["Os controles ficam em Dados e privacidade. Para sua proteção, a exportação e a exclusão exigem uma conta autenticada e o serviço de privacidade conectado.", "These controls are in Data and privacy. For your protection, export and deletion require an authenticated account and a connected privacy service."],
    ["Prévia do novo layout da central Minha Conta OrdaX para avaliação.", "Preview of the new OrdaX My Account center layout for evaluation."],
    ["Minha Conta — Prévia 2 — OrdaX OS", "My Account — Preview 2 — OrdaX OS"],
    ["OrdaX OS — início", "OrdaX OS — home"],
    ["Navegação da conta", "Account navigation"],
    ["Localização", "Location"],
    ["Todas as áreas da conta", "All account areas"],
    ["Prévia 2 · Conta oficial", "Preview 2 · Official account"],
    ["Serviços não conectados", "Services not connected"],
    ["Abrir Conta oficial", "Open official account"],
    ["Esta prévia precisa de JavaScript para exibir as seções da conta.", "This preview requires JavaScript to display account sections."],
    ["Prévia 2", "Preview 2"],
    ["Armazenamento", "Storage"],
    ["Central de ajuda", "Help center"],
    ["IA", "AI"],
    ["APIs", "APIs"],
    ["English", "English"],
    ["Español", "Español"],
    ["Gerencie sua identidade, assinatura, segurança e preferências na Conta OrdaX.", "Manage your identity, subscription, security and preferences in your OrdaX Account."],
    ["Ative o JavaScript para acessar as seções da sua conta.", "Enable JavaScript to access your account sections."],
    ["Voltar ao site", "Back to the website"],
    ["O idioma deste navegador é salvo pelas preferências oficiais do site.", "This browser language is saved by the official site preferences."],
    ["Preferências da conta estarão disponíveis quando o serviço oficial estiver conectado.", "Account preferences will be available when the official service is connected."],
    ["Contas conectadas e autorizações de aplicativos.", "Connected accounts and app authorizations."],
    ["Integrações OrdaX", "OrdaX integrations"],
    ["Conexões autorizadas", "Authorized connections"],
    ["Revogação de conexões", "Revoke connections"],
    ["Integrações não disponíveis", "Integrations unavailable"],
    ["As conexões autorizadas serão exibidas pelo serviço oficial de integrações.", "Authorized connections will be shown by the official integrations service."],
    ["Minha Conta — OrdaX OS", "My Account — OrdaX OS"],
    ["Integrações", "Integrations"],
  ];

  const SEMANTIC = Object.freeze({
    "account.usage.unavailablePeriod": ["Dados indisponíveis · {period}", "Data unavailable · {period}"],
    "account.activity.period": ["O histórico de “{period}” será exibido quando o serviço de atividade estiver conectado.", "History for “{period}” will appear when the activity service is connected."],
    "account.mobile.navigation": ["Navegação da conta no celular", "Mobile account navigation"],
    "account.search.matches": ["Seções encontradas: {count}.", "Sections found: {count}."],
    "web.entry.checking.title": ["Verificando disponibilidade", "Checking availability"],
    "web.entry.checking.detail": ["Consultando sua sessão e o acesso ao OrdaX Web.", "Checking your session and access to OrdaX Web."],
    "web.entry.anonymous.title": ["Entre para continuar", "Sign in to continue"],
    "web.entry.anonymous.detail": ["Use sua Conta OrdaX para consultar o acesso ao Web.", "Use your OrdaX Account to check Web access."],
    "web.entry.ready.title": ["Seu espaço está disponível", "Your workspace is available"],
    "web.entry.ready.detail": ["Abra o OrdaX Web para continuar. As permissões são verificadas pelo sistema.", "Open OrdaX Web to continue. The system verifies your permissions."],
    "web.entry.pending.title": ["OrdaX Web em preparação", "OrdaX Web is being prepared"],
    "web.entry.pending.detail": ["Sua sessão está ativa. A entrada do produto Web ainda não está disponível neste site.", "Your session is active. The Web product entry is not available on this website yet."],
    "web.entry.error.title": ["Não foi possível verificar o acesso", "We could not verify access"],
    "web.entry.error.detail": ["Tente novamente. Nenhum espaço ou dado pessoal será aberto sem verificação.", "Try again. No workspace or personal data will open without verification."],
    "account.navigation.account": ["Minha conta", "My account"],
    "playground.note.initialTitle": ["Uma ideia começa aqui", "An idea starts here"],
    "playground.note.initialBody": ["Um espaço para pensar com calma.\n\nEscreva algo aqui e veja sua ideia aparecer na outra tela.", "A space to think calmly.\n\nWrite something here and watch your idea appear on the other screen."],
    "playground.appsOnDevice": ["Apps no {device}", "Apps on {device}"],
    "playground.appOnDevice": ["{app} no {device}", "{app} on {device}"],
    "playground.noteTitleOnDevice": ["Título da nota no {device}", "Note title on {device}"],
    "playground.noteBodyOnDevice": ["Texto da nota no {device}", "Note text on {device}"],
    "playground.changeOnDevice": ["Alteração no {device} refletida nas duas telas. Simulação local.", "Change on {device} reflected on both screens. Local simulation."],
    "locale.selector.label": ["Idioma", "Language"],
    "locale.selector.pt-BR": ["Português", "Português"],
    "locale.selector.en-US": ["English", "English"],
    "site.navigation.menu": ["Menu", "Menu"],
    "site.navigation.toggle": ["Alternar navegação principal", "Toggle primary navigation"],
    "site.action.signup.compact": ["Cadastrar", "Sign up"],
    "identity.login.ready.title": ["Acesso disponível", "Sign-in available"],
    "identity.login.ready.detail": ["Continue para o serviço seguro de identidade OrdaX.", "Continue to the secure OrdaX identity service."],
    "identity.login.gated.title": ["Acesso temporariamente indisponível", "Sign-in temporarily unavailable"],
    "identity.login.gated.detail": ["Não foi possível liberar o acesso agora. Tente novamente mais tarde.", "Sign-in could not be enabled right now. Please try again later."],
    "identity.register.ready.title": ["Cadastro disponível", "Registration available"],
    "identity.register.ready.detail": ["Continue para o serviço seguro de criação da conta OrdaX.", "Continue to the secure OrdaX account creation service."],
    "identity.register.gated.title": ["Cadastro temporariamente indisponível", "Registration temporarily unavailable"],
    "identity.register.gated.detail": ["Não foi possível liberar o cadastro agora. Tente novamente mais tarde.", "Registration could not be enabled right now. Please try again later."],
    "identity.recover.ready.title": ["Recuperação disponível", "Recovery available"],
    "identity.recover.ready.detail": ["Informe o e-mail da Conta OrdaX para receber as instruções de recuperação.", "Enter the OrdaX Account email to receive recovery instructions."],
    "identity.recover.gated.title": ["Recuperação temporariamente indisponível", "Recovery temporarily unavailable"],
    "identity.recover.gated.detail": ["Não foi possível liberar a recuperação agora. Tente novamente mais tarde.", "Recovery could not be enabled right now. Please try again later."],
    "identity.recoverComplete.ready.title": ["Sessão de recuperação validada", "Recovery session validated"],
    "identity.recoverComplete.ready.detail": ["Defina e confirme a nova credencial para concluir a recuperação.", "Set and confirm the new credential to complete recovery."],
    "identity.recoverComplete.gated.title": ["Alteração de senha indisponível", "Password change unavailable"],
    "identity.recoverComplete.gated.detail": ["Não foi possível liberar a alteração de senha agora. Tente novamente mais tarde.", "Password changes could not be enabled right now. Please try again later."],
    "account.session.checking.title": ["Verificando sua sessão", "Verifying your session"],
    "account.session.checking.detail": ["Consultando o serviço oficial de identidade.", "Checking the official identity service."],
    "account.session.active.title": ["Sessão ativa e verificada", "Active, verified session"],
    "account.session.active.detail": ["Sua Conta OrdaX está autenticada neste navegador.", "Your OrdaX Account is authenticated in this browser."],
    "account.session.anonymous.title": ["Sessão não iniciada", "Session not started"],
    "account.session.anonymous.detail": ["Entre na sua Conta OrdaX para continuar.", "Sign in to your OrdaX Account to continue."],
    "account.session.unavailable.title": ["Verificação de sessão indisponível", "Session verification unavailable"],
    "account.session.unavailable.detail": ["O serviço de autenticação não respondeu corretamente. Seus dados continuam protegidos.", "The authentication service did not respond correctly. Your data remains protected."],
    "account.session.emailUnavailable": ["E-mail não disponível", "Email unavailable"],
    "account.session.leaving.title": ["Saindo da conta", "Signing out"],
    "account.session.leaving.detail": ["Aguardando o serviço de identidade encerrar esta sessão.", "Waiting for the identity service to end this session."],
    "identity.unavailable.title": ["Indisponível", "Unavailable"],
    "identity.unavailable.detail": ["Este fluxo não está configurado.", "This flow is not configured."],
    "identity.notice.login.cadastroVerifiqueEmail": ["Cadastro recebido. Verifique seu e-mail para confirmar a conta antes de entrar.", "Registration received. Check your email to confirm your account before signing in."],
    "identity.notice.login.cadastroConfirmado": ["E-mail confirmado. Entre na sua Conta OrdaX para continuar.", "Email confirmed. Sign in to your OrdaX Account to continue."],
    "identity.notice.login.erroFormulario": ["Revise o e-mail e a senha informados.", "Check the email and password you entered."],
    "identity.notice.login.erroCredenciais": ["Não foi possível entrar. Confira suas credenciais e tente novamente.", "We could not sign you in. Check your credentials and try again."],
    "identity.notice.login.erroConfirmacaoInvalida": ["O link de confirmação expirou ou já foi usado. Entre normalmente se seu e-mail já estiver confirmado.", "The confirmation link has expired or has already been used. Sign in normally if your email is already confirmed."],
    "identity.notice.login.erroConfirmacaoIndisponivel": ["Não foi possível verificar o e-mail agora. Tente novamente mais tarde.", "We could not verify your email right now. Please try again later."],
    "identity.notice.login.erroVerificacaoFalhou": ["A verificação de segurança não foi concluída. Refaça a verificação e tente entrar novamente.", "The security check was not completed. Complete the check again and try signing in again."],
    "identity.notice.login.erroSegurancaIndisponivel": ["A verificação de segurança está temporariamente indisponível. Tente novamente mais tarde.", "The security check is temporarily unavailable. Please try again later."],
    "identity.notice.login.erroValidacaoContaIndisponivel": ["A validação da conta está indisponível. Tente novamente mais tarde.", "Account validation is unavailable. Please try again later."],
    "identity.notice.login.erroContaRequerReconciliacao": ["Sua conta precisa de validação adicional antes do acesso público.", "Your account needs additional validation before public access."],
    "identity.notice.register.erroFormulario": ["Revise os dados de cadastro.", "Check your registration details."],
    "identity.notice.register.erroAceiteLegal": ["É necessário ler e aceitar os documentos vigentes.", "You must read and accept the current documents."],
    "identity.notice.register.erroSenha": ["Escolha uma senha com pelo menos 12 caracteres.", "Choose a password with at least 12 characters."],
    "identity.notice.register.erroSenhaComprometida": ["Essa senha foi encontrada em vazamentos. Escolha outra.", "That password was found in data breaches. Choose another one."],
    "identity.notice.register.erroSegurancaIndisponivel": ["A verificação de segurança está indisponível. Tente novamente mais tarde.", "The security check is unavailable. Please try again later."],
    "identity.notice.register.erroVerificacaoFalhou": ["A verificação de segurança não foi concluída. Refaça a verificação antes de criar sua conta.", "The security check was not completed. Complete the check again before creating your account."],
    "identity.notice.register.erroPoliticaLegalIndisponivel": ["A política de cadastro está indisponível. O cadastro não foi concluído.", "The registration policy is unavailable. Registration was not completed."],
    "identity.notice.register.erroCadastro": ["Não foi possível concluir o cadastro. Revise os dados e tente novamente.", "We could not complete registration. Check your details and try again."],
    "identity.notice.recover.erroFormulario": ["Informe um e-mail válido.", "Enter a valid email address."],
    "identity.notice.recover.erroVerificacaoFalhou": ["A verificação de segurança falhou. Tente novamente.", "The security check failed. Please try again."],
    "identity.notice.recover.erroSegurancaIndisponivel": ["A verificação de segurança está indisponível. Tente novamente mais tarde.", "The security check is unavailable. Please try again later."],
    "download.action": ["Baixar", "Download"],
    "compliance.open": ["Abrir", "Open"],
    "compliance.thirdParty.label": ["Avisos e licenças de terceiros", "Third-party notices and licenses"],
    "compliance.thirdParty.action": ["Avisos", "Notices"],
    "compliance.source.label": ["Pacote de código-fonte aplicável", "Applicable source-code package"],
    "compliance.source.action": ["Código-fonte", "Source code"],
    "compliance.heading": ["CONFORMIDADE DA RELEASE", "RELEASE COMPLIANCE"],
    "compliance.intro": ["Inventário, avisos e pacote de código-fonte vinculados aos mesmos bytes publicados.", "Inventory, notices, and source-code package bound to the same published bytes."],
    "release.public": ["release pública", "public release"],
    "download.empty.title": ["Nenhuma release pública disponível", "No public release available"],
    "download.empty.detail": ["Os downloads aparecerão aqui quando uma release for autorizada para publicação.", "Downloads will appear here when a release is authorized for publication."],
    "download.ready.title": ["Releases públicas verificadas", "Verified public releases"],
    "download.ready.detail": ["Os downloads abaixo incluem integridade e material de conformidade vinculados à mesma release.", "The downloads below include integrity and compliance material bound to the same release."],
    "download.error.title": ["Catálogo temporariamente indisponível", "Catalog temporarily unavailable"],
    "download.error.detail": ["Nenhum download será oferecido até a fonte autorizada de releases responder corretamente.", "No download will be offered until the authorized release source responds correctly."],
    "compliance.empty.title": ["Nenhuma release pública ainda", "No public release yet"],
    "compliance.empty.detail": ["Quando a primeira release for autorizada, SBOM, avisos de terceiros e código-fonte aplicável aparecerão aqui.", "When the first release is authorized, its SBOM, third-party notices, and applicable source code will appear here."],
    "compliance.ready.title": ["Conformidade publicada por release", "Compliance published per release"],
    "compliance.ready.detail": ["Cada conjunto abaixo está vinculado por tamanho e SHA-256 à release pública correspondente.", "Each set below is bound by size and SHA-256 to the corresponding public release."],
    "compliance.error.title": ["Catálogo de conformidade indisponível", "Compliance catalog unavailable"],
    "compliance.error.detail": ["Nenhum material será anunciado até a fonte autorizada responder corretamente.", "No material will be announced until the authorized source responds correctly."]
  });

  const messages = {
    "pt-BR": Object.create(null),
    "en-US": Object.create(null),
  };
  const sourceIndex = Object.create(null);

  function register(id, ptBR, enUS) {
    if (messages["pt-BR"][id] !== undefined || messages["en-US"][id] !== undefined) {
      throw new Error(`duplicate-public-site-message-id:${id}`);
    }
    messages["pt-BR"][id] = ptBR;
    messages["en-US"][id] = enUS;
    if (sourceIndex[ptBR] === undefined) sourceIndex[ptBR] = id;
  }

  register("landing.navigation.control", "Controle e segurança", "Control and security");
  register("landing.navigation.questions", "Dúvidas", "Questions");

  register("identity.javascriptRequired", "Ative o JavaScript para acessar sua conta. Os links de privacidade e termos continuam disponíveis.", "Enable JavaScript to access your account. Privacy and terms links remain available.");
  register("identity.layoutPreview.title", "Prévia de layout", "Layout preview");
  register("identity.layoutPreview.detail", "Somente leitura. Nenhum dado é enviado e nenhuma sessão é iniciada.", "Read only. No data is sent and no session is started.");

  register("account.help.resultCount", "Resultados: {count}", "Results: {count}");
  register("account.help.channel", "Atendimento da conta", "Account support");
  register("account.help.intro", "Busque uma resposta ou vá direto à área da sua conta.", "Find an answer or go straight to the relevant account area.");
  register("account.help.shortcuts", "Atalhos de ajuda", "Help shortcuts");
  register("account.help.clear", "Limpar busca de ajuda", "Clear help search");
  register("account.help.empty", "Nenhuma resposta encontrada", "No answers found");
  register("account.help.emptyHint", "Tente buscar por plano, fatura, senha ou dados.", "Try searching for plan, invoice, password or data.");
  register("account.help.reset", "Ver todas as perguntas", "View all questions");
  register("account.help.support", "Atendimento OrdaX", "OrdaX support");
  register("account.help.pending", "O canal de atendimento ainda não está conectado. Por enquanto, nenhuma solicitação pode ser enviada por aqui.", "The support channel is not connected yet. For now, requests cannot be sent here.");
  register("account.help.availability", "Consultar atendimento", "Check support availability");
  register("account.help.usageAnswer", "Em Consumo e limites, escolha o recurso e o período que deseja consultar. Os valores serão exibidos quando a medição de uso estiver conectada.", "In Usage and limits, choose the resource and period you want to view. Values will appear when usage metering is connected.");
  register("account.help.securityAnswer", "Consulte a sessão deste navegador em Segurança e acesso. Alteração de senha, verificação em duas etapas e recuperação ainda aguardam integração.", "View this browser session in Security and access. Password changes, two-step verification and recovery still await integration.");
  register("account.activity.intro", "Acessos e alterações da sua conta, organizados por período.", "Account sign-ins and changes, organized by period.");
  register("account.activity.unavailable", "Histórico ainda não disponível", "History not yet available");
  register("account.activity.unknown", "Sem acesso ao histórico, não é possível confirmar a ausência de eventos neste período.", "Without access to the history, it is not possible to confirm that no events occurred during this period.");
  register("account.activity.related", "Acesso e proteção", "Access and protection");

  register("account.subscription.limitsTitle", "Limites da conta", "Account limits");
  register("account.subscription.preparation", "Em preparação", "In preparation");
  register("account.subscription.pricePending", "Preço não publicado", "Price not published");
  register("account.subscription.benefitsPending", "Os benefícios e limites comerciais ainda não estão disponíveis para consulta.", "Commercial benefits and limits are not yet available to view.");
  register("account.subscription.select", "Selecionar plano", "Select plan");
  register("account.subscription.currentPending", "Seu plano será exibido quando os dados da assinatura estiverem disponíveis.", "Your plan will appear when subscription details are available.");
  register("account.subscription.changesPending", "Alterações e cancelamento aguardam a conexão com o serviço de assinatura.", "Changes and cancellation await connection to the subscription service.");
  register("account.subscription.usageLink", "Ver consumo", "View usage");
  register("account.subscription.limitsIntro", "Consulte a capacidade disponível para cada recurso da sua conta.", "View the capacity available for each account resource.");
  register("account.subscription.limitsPending", "Os limites serão exibidos quando os benefícios da conta estiverem conectados.", "Limits will appear when account benefits are connected.");
  register("account.subscription.compareIntro", "Compare as opções quando o catálogo oficial estiver disponível.", "Compare the options when the official catalog is available.");
  register("account.subscription.related", "Consumo e faturamento", "Usage and billing");

  register("account.billing.summary", "Resumo de pagamento", "Payment summary");
  register("account.billing.amountUnavailable", "Valor não disponível", "Amount unavailable");
  register("account.billing.due", "Vencimento", "Due date");
  register("account.billing.methodsUnavailable", "Métodos não disponíveis", "Payment methods unavailable");
  register("account.billing.methodsPending", "Os métodos cadastrados aparecerão quando o serviço de pagamentos estiver conectado.", "Saved methods will appear when the payment service is connected.");
  register("account.billing.changesPending", "A consulta e as alterações de pagamento aguardam integração.", "Payment viewing and changes await integration.");
  register("account.billing.historyIntro", "Consulte e baixe suas faturas, recibos e documentos de cobrança.", "View and download your invoices, receipts and billing documents.");
  register("account.billing.documentsUnavailable", "Documentos ainda não disponíveis", "Documents not yet available");
  register("account.billing.historyUnknown", "O histórico indisponível não confirma a ausência de cobranças.", "Unavailable history does not confirm that there are no charges.");
  register("account.billing.taxIdentity", "Identificação fiscal", "Tax identification");
  register("account.billing.contactAddress", "Contato e endereço", "Contact and address");
  register("account.billing.related", "Assinatura e consumo", "Subscription and usage");

  register("account.profile.sessionEmail", "E-mail da sessão atual. A alteração ainda não está disponível.", "Email from the current session. Changes are not available yet.");
  register("account.profile.photoIntro", "Uma imagem para identificar seu perfil nos serviços OrdaX.", "An image to identify your profile across OrdaX services.");
  register("account.profile.photoPending", "A alteração da foto aguarda integração.", "Changing your photo awaits integration.");
  register("account.profile.identityIntro", "Como você se identifica nos serviços OrdaX.", "How you identify yourself across OrdaX services.");
  register("account.profile.displayNameHint", "Nome pelo qual você prefere ser chamado.", "The name you prefer to be called.");
  register("account.profile.contactIntro", "Seu e-mail de acesso e suas informações de contato.", "Your sign-in email and contact information.");
  register("account.profile.emailPending", "O e-mail será exibido quando a consulta da conta estiver disponível.", "Your email will appear when account details are available.");
  register("account.profile.phonePending", "A consulta e a edição do telefone aguardam integração.", "Viewing and editing your phone number await integration.");
  register("account.profile.editPending", "As alterações de perfil e contato ainda não estão disponíveis.", "Profile and contact changes are not available yet.");
  register("account.profile.related", "Segurança e privacidade do perfil", "Profile security and privacy");

  register("account.access.sessionScope", "Esta sessão não informa o estado da senha, da verificação em duas etapas ou de outros acessos.", "This session does not indicate the status of your password, two-step verification or other sign-ins.");
  register("account.access.protectionPending", "Os controles de proteção aguardam integração. Não é possível confirmar sua configuração atual.", "Protection controls await integration. Their current configuration cannot be confirmed.");
  register("account.access.relatedPrivacy", "Acesso e privacidade", "Access and privacy");
  register("account.access.devicesIntro", "Consulte os acessos vinculados à sua conta e gerencie outras sessões.", "View access linked to your account and manage other sessions.");
  register("account.access.deviceColumn", "Dispositivo", "Device");
  register("account.access.activityColumn", "Última atividade", "Last activity");
  register("account.access.devicesUnavailable", "Dispositivos ainda não disponíveis", "Devices not yet available");
  register("account.access.revokePending", "A lista e o encerramento remoto de sessões aguardam integração.", "The session list and remote sign-out await integration.");
  register("account.access.relatedHistory", "Proteção e histórico da conta", "Account protection and history");

  register("account.dataAccess.exportPending", "A solicitação de exportação aguarda integração.", "Data export requests await integration.");
  register("account.dataAccess.deletionPending", "A exclusão da conta ainda não está disponível.", "Account deletion is not available yet.");
  register("account.dataAccess.revocationDescription", "Controle o acesso de aplicativos e serviços à sua conta.", "Control how apps and services access your account.");
  register("account.dataAccess.revocationPending", "A revogação de conexões aguarda integração.", "Revoking connections awaits integration.");
  register("account.dataAccess.consentsUnknown", "Os estados de uso de dados ainda não estão disponíveis. Nenhuma escolha é alterada nesta tela.", "Data-use settings are not available yet. No choices are changed on this screen.");
  register("account.dataAccess.preferencesLink", "Ver preferências", "View preferences");
  register("account.dataAccess.manageData", "Gerenciar meus dados", "Manage my data");
  register("account.dataAccess.manageDataIntro", "Solicite uma cópia dos dados ou gerencie a exclusão da conta.", "Request a copy of your data or manage account deletion.");
  register("account.dataAccess.relatedPreferences", "Preferências e acesso aos dados", "Preferences and data access");
  register("account.dataAccess.connectionsIntro", "Consulte os aplicativos autorizados e as permissões de cada conexão.", "View authorized apps and the permissions for each connection.");
  register("account.dataAccess.appColumn", "Aplicativo ou serviço", "App or service");
  register("account.dataAccess.permissionsColumn", "Permissões", "Permissions");
  register("account.dataAccess.connectionsUnavailable", "Conexões ainda não disponíveis", "Connections not yet available");
  register("account.dataAccess.connectionsUnknown", "Sem a consulta, não é possível confirmar quais conexões estão autorizadas.", "Without the lookup, it is not possible to confirm which connections are authorized.");
  register("account.dataAccess.appsAccess", "Acesso dos aplicativos", "App access");
  register("account.dataAccess.relatedAccess", "Acesso e dados da conta", "Account access and data");

  register("account.usage.chartContext", "Histórico indisponível: {resource} · {period}", "History unavailable: {resource} · {period}");
  register("account.usage.related", "Plano e pagamentos", "Plan and payments");
  register("account.preferences.portal", "Preferências do portal", "Portal preferences");
  register("account.preferences.scope", "Idioma e aparência se referem ao navegador atual.", "Language and appearance refer to the current browser.");
  register("account.preferences.related", "Perfil e ajuda", "Profile and help");

  register("account.notifications.unavailable", "Notificações ainda não disponíveis", "Notifications not yet available");

  register("account.shared.verified", "Recursos verificados", "Verified features");
  register("account.shared.pending", "Os recursos marcados como pendentes ainda aguardam integração.", "Features marked as pending still await integration.");
  register("account.shared.locale", "Idioma do portal", "Portal language");
  register("account.shared.appearance", "Aparência do portal", "Portal appearance");
  register("account.shared.communications", "Preferências de comunicação", "Communication preferences");
  register("account.shared.browser", "Neste navegador", "In this browser");
  register("account.shared.local", "Preferências locais", "Local preferences");
  register("account.shared.preferencesOwner", "Preferências OrdaX", "OrdaX preferences");
  register("account.shared.availability", "Os recursos marcados como pendentes ainda aguardam integração. As preferências locais valem somente neste navegador.", "Features marked as pending still await integration. Local preferences apply only in this browser.");
  register("account.shared.accessTypes", "Tipos de acesso", "Access types");
  register("account.shared.mobile", "Dispositivos móveis", "Mobile devices");
  register("account.shared.consents", "Consulte suas escolhas de uso de dados e de comunicação.", "Review your data use and communication choices.");
  register("account.shared.languageHelp", "Escolha o idioma usado neste portal. Esta escolha vale para este navegador.", "Choose the language used in this portal. This choice applies to this browser.");
  register("account.shared.appearanceHelp", "Esta é a aparência atual deste portal.", "This is the current appearance of this portal.");
  register("account.shared.currentVisual", "Visual atual", "Current appearance");
  register("account.shared.connections", "Conexões da conta", "Account connections");
  register("account.shared.manageConnections", "Gerenciar conexões", "Manage connections");
  register("account.shared.revokeConnections", "Revogar conexões", "Revoke connections");
  register("account.devices.confirmRevokeApp",
    "Revogar {appName} neste computador ({deviceName})? Todas as autorizações desse aplicativo neste computador serão removidas. Outros computadores não serão afetados.",
    "Revoke {appName} on this computer ({deviceName})? All authorizations for this app on this computer will be removed. Other computers will not be affected.");
  register("account.devices.confirmRevokeComputer",
    "Revogar o computador {deviceName} ({deviceId})? Todas as autorizações MCP desta conta neste computador serão removidas.",
    "Revoke computer {deviceName} ({deviceId})? All MCP authorizations for this account on this computer will be removed.");
  register("account.devices.actions", "Ações", "Actions");
  register("account.devices.computer", "Computador", "Computer");
  register("account.devices.app", "Aplicativo", "App");
  register("account.devices.action", "Ação", "Action");
  register("account.devices.connectedApps", "Aplicativos conectados", "Connected apps");
  register("account.devices.loadingComputers", "Carregando computadores", "Loading computers");
  register("account.devices.queryingDevices", "Consultando dispositivos.", "Checking devices.");
  register("account.devices.queryFailed", "Não foi possível consultar os dispositivos.", "Could not retrieve devices.");
  register("account.devices.emptyComputers", "Nenhum computador conectado", "No connected computers");
  register("account.devices.emptyComputersDetail", "Os computadores conectados ao OrdaX MCP aparecerão aqui.", "Computers connected to OrdaX MCP will appear here.");
  register("account.devices.anonymousDetail", "A lista de computadores conectados ao OrdaX MCP aparece depois que você entrar.", "The list of computers connected to OrdaX MCP appears after you sign in.");
  register("account.devices.overview", "Computadores e aplicativos conectados ao OrdaX MCP.", "Computers and apps connected to OrdaX MCP.");
  register("account.devices.revokeComputer", "Revogar computador", "Revoke computer");
  register("account.devices.loadingApps", "Carregando aplicativos", "Loading apps");
  register("account.devices.appsUnavailable", "Aplicativos indisponíveis", "Apps unavailable");
  register("account.devices.expired", "Expirado", "Expired");
  register("account.devices.emptyApps", "Nenhum aplicativo conectado neste computador.", "No apps are connected to this computer.");
  register("account.devices.appRevoked", "Aplicativo desconectado.", "App disconnected.");
  register("account.devices.appRevokeUnconfirmed", "Não foi possível confirmar a desconexão. Atualize a lista antes de tentar novamente.", "The disconnection could not be confirmed. Refresh the list before trying again.");
  register("account.devices.computerRevoked", "Computador revogado.", "Computer revoked.");
  register("account.devices.computerRevokeUnconfirmed", "Não foi possível confirmar a revogação. Atualize a lista.", "The revocation could not be confirmed. Refresh the list.");

  register("account.details.exportUsage", "Exportação de consumo", "Usage export");
  register("account.details.currentSubscription", "Assinatura atual", "Current subscription");
  register("account.details.subscriptionIntro", "Consulte seu plano, o ciclo de cobrança e a próxima renovação.", "Check your plan, billing cycle, and next renewal.");
  register("account.details.catalogUnavailable", "Catálogo de planos indisponível", "Plan catalog unavailable");
  register("account.details.catalogPending", "Os planos e benefícios serão exibidos aqui quando o catálogo oficial estiver disponível.", "Plans and benefits will appear here when the official catalog is available.");
  register("account.details.resources", "Recursos da conta", "Account resources");
  register("account.details.resourceIntro", "Consulte o uso e os limites de cada recurso.", "Check usage and limits for each resource.");
  register("account.details.usageHistory", "Histórico de utilização", "Usage history");
  register("account.details.usagePending", "Selecione um recurso e um período. Os valores serão exibidos quando a medição estiver conectada.", "Select a resource and a period. Values will appear when usage metering is connected.");
  register("account.details.unverifiedSession", "Sessão não verificada", "Session not verified");
  register("account.details.password", "Senha usada para entrar na sua conta.", "Password used to sign in to your account.");
  register("account.details.protection", "Proteção da conta", "Account protection");
  register("account.details.fiscalIntro", "Informações usadas nos documentos de cobrança.", "Information used on billing documents.");

  register("account.structure.profilePending", "A edição dos dados e da foto ainda não está disponível.", "Profile and photo editing are not available yet.");
  register("account.structure.personalInfo", "Informações pessoais", "Personal information");
  register("account.structure.contact", "Contato", "Contact");
  register("account.structure.navAccount", "Minha conta", "My account");
  register("account.structure.navServices", "Plano e serviços", "Plan and services");
  register("account.structure.navSecurity", "Segurança e privacidade", "Security and privacy");
  register("account.structure.navPreferences", "Preferências e conexões", "Preferences and connections");
  register("account.structure.preview", "Somente visualização. Recursos pendentes estão sinalizados nas seções.", "View only. Pending features are identified in each section.");
  register("account.structure.intro", "Seu perfil, seus serviços e suas escolhas.", "Your profile, services, and choices.");
  register("account.structure.profile", "SEU PERFIL ORDAX", "YOUR ORDAX PROFILE");
  register("account.structure.email", "E-mail não disponível", "Email unavailable");
  register("account.structure.type", "Tipo de conta", "Account type");
  register("account.structure.oneAccount", "Uma conta.", "One account.");
  register("account.structure.services", "Plano e faturamento", "Plan and billing");
  register("account.structure.details", "Ver detalhes", "View details");
  register("account.structure.resource", "Recurso", "Resource");
  register("account.structure.use", "Uso", "Usage");
  register("account.structure.limit", "Limite", "Limit");
  register("account.structure.history", "Histórico de consumo", "Usage history");
  register("account.structure.access", "Acesso e preferências", "Access and preferences");
  register("account.structure.safety", "Cuide do acesso à sua conta e dos dispositivos conectados.", "Manage access to your account and connected devices.");
  register("account.structure.choices", "Preferências e dados", "Preferences and data");
  register("account.structure.help", "Encontre respostas sobre sua conta, assinatura e segurança.", "Find answers about your account, subscription, and security.");
  register("account.structure.back", "Voltar ao site", "Back to the website");
  register("account.structure.availability", "Disponibilidade dos recursos", "Feature availability");
  register("account.structure.areaHelp", "Dúvidas sobre esta área?", "Questions about this area?");

  register("account.refinement.searchClear", "Limpar busca", "Clear search");
  register("account.refinement.searchKeyboard", "Use as setas para navegar e Enter para abrir.", "Use the arrow keys to navigate and Enter to open.");
  register("account.refinement.searchSingle", "Área encontrada: {count}", "Area found: {count}");
  register("account.refinement.searchCount", "Áreas encontradas: {count}", "Areas found: {count}");
  register("account.refinement.searchHint", "Tente buscar por senha, faturas, perfil ou dispositivos.", "Try searching for password, invoices, profile, or devices.");
  register("account.refinement.searchAreas", "Áreas da conta", "Account areas");
  register("account.refinement.availability", "Consulte o que já está conectado e o que ainda aguarda integração. Os recursos pendentes permanecem nesta seção.", "See what is connected and what still awaits integration. Pending features remain in this section.");
  register("account.refinement.light", "Claro", "Light");
  register("account.refinement.pendingEdit", "A edição aguarda a integração deste recurso.", "Editing awaits integration of this feature.");
  register("account.refinement.state", "Estado da conta", "Account status");

  // Account presentation consumes the same Meridian identity tokens.
  register("account.meridian.sessionPreview", "A prévia não representa uma sessão autenticada.", "This preview does not represent an authenticated session.");
  register("account.meridian.001", "Prévia local da Conta", "Local Account preview");
  register("account.meridian.002", "Prévia da conta", "Account preview");
  register("account.meridian.003", "Explore as seções. Nenhuma sessão é simulada e nenhuma alteração é salva na conta. Recursos sem conexão permanecem sinalizados.", "Explore the sections. No session is simulated and no changes are saved to the account. Disconnected features remain identified.");
  register("account.meridian.004", "Ver tela de acesso", "View sign-in screen");
  register("account.meridian.005", "Somente leitura", "Read only");
  register("account.meridian.006", "RECURSOS DESTA SEÇÃO", "FEATURES IN THIS SECTION");
  register("account.meridian.007", "Novas possibilidades em evolução", "New possibilities in development");

  // Recovery pages reuse the public identity components and form preview.
  register("recovery.meridian.001", "Seu acesso.", "Your access.");
  register("recovery.meridian.002", "Um novo começo.", "A fresh start.");
  register("recovery.meridian.003", "Esqueceu a senha? A recuperação começa pelo e-mail cadastrado na sua Conta OrdaX.", "Forgot your password? Recovery starts with the email registered to your OrdaX Account.");
  register("recovery.meridian.004", "Recupere seu acesso.", "Recover your access.");
  register("recovery.meridian.005", "Informe o e-mail da sua conta para receber as instruções de recuperação.", "Enter your account email to receive recovery instructions.");
  register("recovery.meridian.006", "Recuperação temporariamente indisponível", "Recovery temporarily unavailable");
  register("recovery.meridian.007", "Não foi possível liberar a recuperação agora. Tente novamente mais tarde.", "Recovery could not be enabled right now. Please try again later.");
  register("recovery.meridian.008", "Um passo de cada vez.", "One step at a time.");
  register("recovery.meridian.009", "Solicite as instruções e use o link recebido para definir uma nova senha.", "Request the instructions and use the link you receive to set a new password.");
  register("recovery.meridian.010", "Um novo acesso.", "A fresh sign-in.");
  register("recovery.meridian.011", "A mesma conta.", "The same account.");
  register("recovery.meridian.012", "Escolha uma nova senha para continuar usando sua Conta OrdaX. A alteração depende de um link de recuperação válido.", "Choose a new password to continue using your OrdaX Account. A valid recovery link is required to make the change.");
  register("recovery.meridian.013", "Defina sua nova senha.", "Set your new password.");
  register("recovery.meridian.014", "Crie uma senha com pelo menos 12 caracteres e repita no campo de confirmação.", "Create a password with at least 12 characters and repeat it in the confirmation field.");
  register("recovery.meridian.015", "Alteração de senha indisponível", "Password change unavailable");
  register("recovery.meridian.016", "Não foi possível liberar a alteração de senha agora. Tente novamente mais tarde.", "Password changes could not be enabled right now. Please try again later.");
  register("recovery.meridian.017", "Cuide do seu acesso.", "Take care of your access.");
  register("recovery.meridian.018", "Não compartilhe sua senha nem os links de recuperação da sua conta.", "Do not share your password or your account recovery links.");
  register("recovery.meridian.019", "Sua nova senha", "Your new password");
  register("recovery.meridian.020", "Repita a nova senha", "Repeat your new password");

  // Registration uses the shared public identity presentation.
  register("register.meridian.001", "SEU PRIMEIRO PASSO", "YOUR FIRST STEP");
  register("register.meridian.002", "Crie sua identidade no OrdaX e escolha como fazer parte desse universo. Você continua no controle dos seus dados.", "Create your OrdaX identity and choose how to be part of this universe. You stay in control of your data.");
  register("register.meridian.003", "Sua nova Conta OrdaX", "Your new OrdaX Account");
  register("register.meridian.004", "Comece com seu e-mail", "Start with your email");
  register("register.meridian.005", "Conheça os termos antes de continuar", "Read the terms before continuing");
  register("register.meridian.006", "Proteção para o seu acesso", "Protection for your access");
  register("register.meridian.007", "Leia os Termos e a Política de Privacidade para entender como sua conta e seus dados são tratados.", "Read the Terms and Privacy Policy to understand how your account and data are handled.");
  register("register.meridian.008", "Crie sua Conta OrdaX.", "Create your OrdaX Account.");
  register("register.meridian.009", "Use seu e-mail e crie uma senha com pelo menos 12 caracteres. Leia os termos antes de confirmar.", "Use your email and create a password with at least 12 characters. Read the terms before confirming.");
  register("register.meridian.010", "O cadastro será liberado quando a conexão segura estiver disponível.", "Registration will be enabled when a secure connection is available.");

  // Login presentation; Identity behavior and readiness remain in site.js.
  register("login.meridian.001", "Seus mundos.", "Your worlds.");
  register("login.meridian.002", "Uma identidade.", "One identity.");
  register("login.meridian.003", "Acesse seus Spaces e gerencie sua identidade com a mesma Conta OrdaX.", "Access your Spaces and manage your identity with the same OrdaX account.");
  register("login.meridian.004", "Sua Conta OrdaX", "Your OrdaX Account");
  register("login.meridian.005", "Seu acesso ao universo OrdaX", "Your access to the OrdaX universe");
  register("login.meridian.006", "Proteção para o seu acesso", "Protection for your access");
  register("login.meridian.007", "Você escolhe o que compartilhar. Recursos conectados são liberados conforme ficam disponíveis.", "You choose what to share. Connected features are enabled as they become available.");
  register("login.meridian.008", "CONTA ORDAX", "ORDAX ACCOUNT");
  register("login.meridian.009", "Bem-vindo de volta.", "Welcome back.");
  register("login.meridian.010", "Entre com seu e-mail e senha para continuar.", "Sign in with your email and password to continue.");
  register("login.meridian.015", "O formulário de acesso será liberado quando a conexão segura estiver disponível.", "The sign-in form will be enabled when a secure connection is available.");
  register("login.meridian.016", "Seu universo começa aqui.", "Your universe begins here.");

  // Public landing narrative; same locale registry as the rest of the portal.
  register("landing.ecosystem.001", "OrdaX reúne sistema, apps, projetos e inteligência em um ambiente para sua vida e seu trabalho. Conheça a experiência e as formas de começar.", "OrdaX brings your system, apps, projects and intelligence together for life and work. Explore the experience and ways to get started.");
  register("landing.ecosystem.002", "EXPLORE POR DENTRO", "EXPLORE FROM WITHIN");
  register("landing.ecosystem.003", "Veja uma ideia ganhar contexto.", "See an idea gain context.");
  register("landing.ecosystem.004", "Abra o projeto Aurora, explore os arquivos e descubra como a inteligência pode participar do trabalho.", "Open the Aurora project, explore its files and discover how intelligence can help with your work.");
  register("landing.ecosystem.005", "Conheça o OrdaX OS — USB.", "Explore OrdaX OS — USB.");
  register("landing.ecosystem.006", "Experiência", "Experience");
  register("landing.ecosystem.007", "Espaços", "Spaces");
  register("landing.ecosystem.008", "Aplicativos", "Apps");
  register("landing.ecosystem.009", "Onde usar", "Where to use it");
  register("landing.ecosystem.010", "PESSOAS, IDEIAS E POSSIBILIDADES", "PEOPLE, IDEAS AND POSSIBILITIES");
  register("landing.ecosystem.011", "Tudo o que você faz.", "Everything you do.");
  register("landing.ecosystem.012", "Um universo que conecta.", "A universe that connects.");
  register("landing.ecosystem.013", "Organize sua vida, seus projetos e seu trabalho em um só ambiente. Spaces conectam o que faz sentido para você, com aplicativos e inteligência sob seu controle.", "Organize your life, projects and work in one environment. Spaces connect what matters to you, with apps and intelligence under your control.");
  register("landing.ecosystem.014", "Explorar a demonstração", "Explore the demo");
  register("landing.ecosystem.015", "Conhecer o OrdaX OS", "Discover OrdaX OS");
  register("landing.ecosystem.016", "Produto em desenvolvimento. Demonstração interativa, sem instalar.", "Product in development. Interactive demo, no installation required.");
  register("landing.ecosystem.017", "PARA A VIDA. PARA O TRABALHO.", "FOR LIFE. FOR WORK.");
  register("landing.ecosystem.018", "Um sistema. Seus diferentes mundos.", "One system. Your different worlds.");
  register("landing.ecosystem.019", "Conheça a ideia", "Discover the idea");
  register("landing.ecosystem.020", "DO DIA A DIA AO PRÓXIMO PROJETO", "FROM EVERYDAY LIFE TO YOUR NEXT PROJECT");
  register("landing.ecosystem.021", "Menos coisas espalhadas.", "Fewer scattered pieces.");
  register("landing.ecosystem.022", "Mais sentido entre elas.", "More connections between them.");
  register("landing.ecosystem.023", "Um arquivo sozinho conta uma parte da história. O OrdaX aproxima arquivos, aplicativos, atividades e contexto para ajudar você a seguir de onde parou.", "A file on its own tells part of the story. OrdaX brings files, apps, activity and context closer together to help you pick up where you left off.");
  register("landing.ecosystem.024", "Organize por projeto.", "Organize by project.");
  register("landing.ecosystem.025", "Reúna objetivos, referências, arquivos e próximos passos em torno do que você quer realizar. Projetos vão além de desenvolvimento de software.", "Bring goals, references, files and next steps together around what you want to achieve. Projects go beyond software development.");
  register("landing.ecosystem.026", "Mude de contexto.", "Switch context.");
  register("landing.ecosystem.027", "Sua vida pessoal, uma ideia nova e a rotina da empresa podem ter espaços próprios, sem perder a familiaridade do sistema.", "Your personal life, a new idea and your business routine can each have their own space, with the same familiar system.");
  register("landing.ecosystem.028", "Pense com assistência.", "Think with assistance.");
  register("landing.ecosystem.029", "Inteligência perto do trabalho, com o contexto que você permite compartilhar e ações que dependem da sua autorização.", "Intelligence close to your work, with the context you allow it to use and actions that require your authorization.");
  register("landing.ecosystem.030", "ESPAÇOS", "SPACES");
  register("landing.ecosystem.031", "O seu jeito de trabalhar", "Your way of working");
  register("landing.ecosystem.032", "tem lugar aqui.", "belongs here.");
  register("landing.ecosystem.033", "Um Space é um ambiente dedicado ao que você faz. Ele reúne projetos, ferramentas e informações relevantes para aquele contexto. Você escolhe o que faz parte dele.", "A Space is an environment dedicated to what you do. It brings together projects, tools and information relevant to that context. You choose what belongs in it.");
  register("landing.ecosystem.034", "Seus espaços, suas possibilidades", "Your spaces, your possibilities");
  register("landing.ecosystem.035", "EXEMPLOS DE USO", "USAGE EXAMPLES");
  register("landing.ecosystem.036", "Pessoal", "Personal");
  register("landing.ecosystem.037", "Uma vida além das abas.", "Life beyond browser tabs.");
  register("landing.ecosystem.038", "Estudos, planos, referências e projetos que são só seus.", "Studies, plans, references and projects of your own.");
  register("landing.ecosystem.039", "Notas · Arquivos · Calendário", "Notes · Files · Calendar");
  register("landing.ecosystem.040", "Pequeno negócio", "Small business");
  register("landing.ecosystem.041", "Cada rotina no seu lugar.", "Every routine in its place.");
  register("landing.ecosystem.042", "Da pizzaria à empresa: ambientes pensados para diferentes atividades.", "From a pizzeria to a company: environments designed for different activities.");
  register("landing.ecosystem.043", "Equipe · Rotina · Projetos", "Team · Routine · Projects");
  register("landing.ecosystem.044", "Criação e impressão 3D", "Creation and 3D printing");
  register("landing.ecosystem.045", "Da ideia à próxima peça.", "From an idea to the next piece.");
  register("landing.ecosystem.046", "Modelos, referências e etapas de criação em um mesmo contexto.", "Models, references and creative stages in one context.");
  register("landing.ecosystem.047", "Modelos · Arquivos · Etapas", "Models · Files · Stages");
  register("landing.ecosystem.048", "Desenvolvimento", "Development");
  register("landing.ecosystem.049", "Espaço para construir.", "Room to build.");
  register("landing.ecosystem.050", "Projetos, arquivos e ferramentas para explorar soluções com o Studio.", "Projects, files and tools for exploring solutions with Studio.");
  register("landing.ecosystem.051", "Projetos · Studio · Ferramentas", "Projects · Studio · Tools");
  register("landing.ecosystem.052", "Possibilidades em evolução. Os recursos específicos de cada atividade estão em desenvolvimento; estes exemplos não representam soluções comerciais prontas.", "Evolving possibilities. Features for each activity are in development; these examples do not represent finished commercial solutions.");
  register("landing.ecosystem.053", "Conectar também é uma escolha.", "Connection is a choice, too.");
  register("landing.ecosystem.054", "A proposta do OrdaX Network é aproximar Spaces, comunidades, grupos e mensagens, com participação opcional. Sua conta pessoal não se torna pública automaticamente.", "OrdaX Network aims to bring Spaces, communities, groups and messages together through optional participation. Your personal account does not become public automatically.");
  register("landing.ecosystem.055", "Em desenvolvimento", "In development");
  register("landing.ecosystem.056", "Inteligência que acompanha", "Intelligence that follows");
  register("landing.ecosystem.057", "o que você está fazendo.", "what you are working on.");
  register("landing.ecosystem.058", "A assistência faz parte do OrdaX inteiro. Ajuda a relacionar informações, entender o contexto e preparar o próximo passo nos seus projetos e Spaces.", "Assistance is part of the whole OrdaX experience. It helps connect information, understand context and prepare the next step in your projects and Spaces.");
  register("landing.ecosystem.059", "Explore a Intelligence na demonstração", "Explore Intelligence in the demo");
  register("landing.ecosystem.060", "COMO A EXPERIÊNCIA É PENSADA", "HOW THE EXPERIENCE IS DESIGNED");
  register("landing.ecosystem.061", "Você escolhe o contexto.", "You choose the context.");
  register("landing.ecosystem.062", "O projeto, os arquivos e as referências relevantes. Memory ajuda a manter o que importa para continuar.", "The project, files and relevant references. Memory helps retain what matters so you can keep going.");
  register("landing.ecosystem.063", "A inteligência ajuda a entender.", "Intelligence helps you understand.");
  register("landing.ecosystem.064", "Análises, conexões e sugestões a partir do contexto permitido.", "Analysis, connections and suggestions based on the permitted context.");
  register("landing.ecosystem.065", "Você decide a próxima ação.", "You decide the next action.");
  register("landing.ecosystem.066", "Uma sugestão não é uma autorização. Ferramentas e ações respeitam as permissões do ambiente.", "A suggestion is not authorization. Tools and actions respect the permissions of your environment.");
  register("landing.ecosystem.067", "Inferência local já integra o desenvolvimento do OrdaX OS. A disponibilidade depende do modo, do modelo e do dispositivo; o acesso público ainda está em evolução.", "Local inference is already part of OrdaX OS development. Availability depends on the mode, model and device; public access is still evolving.");
  register("landing.ecosystem.068", "Modelos, com escolha.", "Models, with choice.");
  register("landing.ecosystem.069", "O caminho inclui modelos locais e provedores externos. Cada integração precisa estar disponível e ser autorizada.", "The direction includes local models and external providers. Each integration must be available and authorized.");
  register("landing.ecosystem.070", "Sua IA externa, com limites.", "Your external AI, with boundaries.");
  register("landing.ecosystem.071", "Conectar uma ferramenta como o ChatGPT ao OrdaX é outra experiência, em evolução, com permissões próprias. Isso não libera controle automático do computador.", "Connecting a tool such as ChatGPT to OrdaX is a separate, evolving experience with its own permissions. It does not grant automatic control of your computer.");
  register("landing.ecosystem.072", "APLICATIVOS QUE FAZEM PARTE", "APPS THAT BELONG");
  register("landing.ecosystem.073", "Das pequenas tarefas", "From small tasks");
  register("landing.ecosystem.074", "às grandes ideias.", "to big ideas.");
  register("landing.ecosystem.075", "Um ecossistema próprio para escrever, organizar, criar e desenvolver. Conta, Ajustes, Sistema e Loja dão suporte à experiência.", "An ecosystem of its own for writing, organizing, creating and developing. Account, Settings, System and Store support the experience.");
  register("landing.ecosystem.076", "Arquivos", "Files");
  register("landing.ecosystem.077", "Documentos e referências", "Documents and references");
  register("landing.ecosystem.078", "Notas", "Notes");
  register("landing.ecosystem.079", "Ideias que merecem ficar", "Ideas worth keeping");
  register("landing.ecosystem.080", "Internet", "Internet");
  register("landing.ecosystem.081", "Pesquisa e descoberta", "Research and discovery");
  register("landing.ecosystem.082", "Projetos", "Projects");
  register("landing.ecosystem.083", "Trabalho com contexto", "Work with context");
  register("landing.ecosystem.084", "Activity", "Activity");
  register("landing.ecosystem.085", "O percurso do seu trabalho", "The journey of your work");
  register("landing.ecosystem.086", "Utilitários", "Utilities");
  register("landing.ecosystem.087", "Calculadora, Relógio e Conversor", "Calculator, Clock and Converter");
  register("landing.ecosystem.088", "Criação e mídia", "Creation and media");
  register("landing.ecosystem.089", "Imagens, PDF, Mídia e Desenho", "Images, PDF, Media and Drawing");
  register("landing.ecosystem.090", "Ferramentas", "Tools");
  register("landing.ecosystem.091", "Cores, Texto e Mapa de Caracteres", "Colors, Text and Character Map");
  register("landing.ecosystem.092", "Portfólio em desenvolvimento. Os aplicativos incluídos e os recursos disponíveis variam conforme o modo e a versão publicada.", "Portfolio in development. Included apps and available features vary by mode and published release.");
  register("landing.ecosystem.093", "Um lugar para desenvolver", "A place to develop");
  register("landing.ecosystem.094", "o que vem depois.", "what comes next.");
  register("landing.ecosystem.095", "Arquivos, edição, Git, tarefas, checkpoints e prévias no contexto do projeto. O Studio participa do ecossistema de Projetos, com ferramentas autorizadas e liberdade de escolha de provedor de IA.", "Files, editing, Git, tasks, checkpoints and previews in your project context. Studio participates in the Projects ecosystem, with authorized tools and freedom to choose an AI provider.");
  register("landing.ecosystem.096", "IDEIA", "IDEA");
  register("landing.ecosystem.097", "PROJETO", "PROJECT");
  register("landing.ecosystem.098", "CRIAÇÃO", "CREATION");
  register("landing.ecosystem.099", "Em desenvolvimento para OrdaX OS e Windows. Recursos e integrações evoluem por ambiente.", "In development for OrdaX OS and Windows. Features and integrations evolve for each environment.");
  register("landing.ecosystem.100", "LOJA ORDAX", "ORDAX STORE");
  register("landing.ecosystem.101", "Seu OrdaX pode", "Your OrdaX can");
  register("landing.ecosystem.102", "ganhar possibilidades.", "gain new possibilities.");
  register("landing.ecosystem.103", "Descobrir aplicativos, acompanhar instalações e gerenciar atualizações em um lugar. A Loja apresenta os componentes; o sistema verifica e autoriza a instalação.", "Discover apps, track installations and manage updates in one place. The Store presents components; the system verifies and authorizes installation.");
  register("landing.ecosystem.104", "Descoberta de aplicativos", "App discovery");
  register("landing.ecosystem.105", "Instalação e gerenciamento", "Installation and management");
  register("landing.ecosystem.106", "Atualizações de componentes", "Component updates");
  register("landing.ecosystem.107", "Experiência em evolução. Modelos, conectores e extensões fazem parte da direção futura, conforme forem liberados.", "An evolving experience. Models, connectors and extensions are part of the future direction, as they become available.");
  register("landing.ecosystem.108", "UM ORDAX, VÁRIAS FORMAS DE ACESSAR", "ONE ORDAX, MANY WAYS TO ACCESS IT");
  register("landing.ecosystem.109", "O mesmo universo.", "The same universe.");
  register("landing.ecosystem.110", "Mais caminhos até ele.", "More ways to reach it.");
  register("landing.ecosystem.111", "Computador, navegador e telefone fazem parte da mesma direção: sua identidade, seus Spaces e seus projetos acompanhando você. Cada modo tem seu próprio ritmo de disponibilidade.", "Computer, browser and phone share one direction: your identity, Spaces and projects following you. Each mode has its own availability timeline.");
  register("landing.ecosystem.osImageTitle", "OrdaX OS — imagem oficial", "OrdaX OS — official image");
  register("landing.ecosystem.osImageCopy", "A imagem oficial completa e assinada está em preparação. Quando publicada, será gravada com uma ferramenta externa, como Rufus.", "The complete signed official image is being prepared. Once published, it will be written with an external tool such as Rufus.");
  register("landing.ecosystem.osImageStatus", "Em preparação", "In preparation");
  register("landing.ecosystem.osImageLink", "Ver preparação da imagem", "View image preparation");
  register("landing.faq.osImage.question", "Como vou preparar o OrdaX OS?", "How will I prepare OrdaX OS?");
  register("landing.faq.osImage.answer", "Quando a imagem oficial completa e assinada estiver disponível, ela poderá ser gravada em USB com uma ferramenta externa, como Rufus. O bootstrap atual não é a imagem final.", "When the complete signed official image is available, it can be written to USB with an external tool such as Rufus. The current bootstrap is not the final image.");
  register("landing.ecosystem.113", "Em homologação", "Under validation");
  register("landing.ecosystem.114", "Conhecer o caminho USB", "Explore the USB path");
  register("landing.ecosystem.115", "A experiência OrdaX no navegador, com acesso sujeito à liberação.", "The OrdaX experience in your browser, with access subject to availability.");
  register("landing.ecosystem.116", "Consultar acesso ao Web", "Check Web access");
  register("landing.ecosystem.117", "A direção para Android e iPhone, com uma experiência adaptada à tela.", "The direction for Android and iPhone, with an experience adapted to the screen.");
  register("landing.ecosystem.118", "Mais uma forma de acessar o ecossistema no computador.", "Another way to access the ecosystem on your computer.");
  register("landing.ecosystem.120", "A continuidade completa entre dispositivos ainda está em desenvolvimento. A conexão entre notebook e telefone nesta página é uma simulação, não uma sincronização de conta.", "Full continuity across devices is still in development. The connection between the laptop and phone on this page is a simulation, not account synchronization.");
  register("landing.ecosystem.121", "COMEÇAR PELO USB", "START WITH USB");
  register("landing.ecosystem.122", "Seu computador.", "Your computer.");
  register("landing.ecosystem.123", "Um novo ambiente.", "A new environment.");
  register("landing.ecosystem.124", "OrdaX OS é o sistema operacional do ecossistema. A imagem oficial completa para USB ainda está em preparação.", "OrdaX OS is the operating system of the ecosystem. The complete official USB image is still being prepared.");
  register("landing.ecosystem.125", "Ver preparação e downloads", "View preparation and downloads");
  register("landing.ecosystem.126", "Prepare seu USB.", "Prepare your USB.");
  register("landing.ecosystem.127", "A imagem completa será disponibilizada depois da validação de integridade, inicialização e recuperação.", "The complete image will be published after integrity, boot, and recovery validation.");
  register("landing.ecosystem.128", "Inicie o OrdaX.", "Start OrdaX.");
  register("landing.ecosystem.129", "Inicie um computador compatível pelo USB e siga as orientações de configuração.", "Boot a compatible computer from USB and follow the setup instructions.");
  register("landing.ecosystem.130", "Faça o espaço ser seu.", "Make the space your own.");
  register("landing.ecosystem.131", "Explore o sistema, seus aplicativos e projetos. Conta online é opcional para o uso básico pelo USB.", "Explore the system, its apps and projects. An online account is optional for basic USB use.");
  register("landing.ecosystem.132", "CONFIANÇA NO DIA A DIA", "EVERYDAY CONFIDENCE");
  register("landing.ecosystem.133", "Evoluir, com você", "Evolving, with you");
  register("landing.ecosystem.134", "no controle.", "in control.");
  register("landing.ecosystem.135", "Permissões, separação de dados e recuperação fazem parte da base do OrdaX. As proteções evoluem junto com a validação do sistema nos dispositivos compatíveis.", "Permissions, data separation and recovery are part of the OrdaX foundation. Protections evolve alongside system validation on compatible devices.");
  register("landing.ecosystem.136", "Ações autorizadas.", "Authorized actions.");
  register("landing.ecosystem.137", "Acesso a ferramentas e dados deve respeitar o que você permite, inclusive quando há inteligência artificial envolvida.", "Access to tools and data must respect what you permit, including when artificial intelligence is involved.");
  register("landing.ecosystem.138", "Atualizações verificadas.", "Verified updates.");
  register("landing.ecosystem.139", "O sistema verifica componentes oficiais antes de ativá-los. A evolução de um componente não precisa exigir a troca de todo o ambiente.", "The system verifies official components before activating them. Evolving a component does not have to mean replacing the whole environment.");
  register("landing.ecosystem.140", "Um caminho para voltar.", "A way back.");
  register("landing.ecosystem.141", "Recuperação e retorno à versão conhecida fazem parte do projeto. Falhas em componentes opcionais devem ficar isoladas para preservar o funcionamento do sistema.", "Recovery and returning to a known version are part of the design. Failures in optional components should remain isolated to preserve system operation.");
  register("landing.ecosystem.142", "ANTES DE COMEÇAR", "BEFORE YOU START");
  register("landing.ecosystem.143", "Pode perguntar.", "Good questions.");
  register("landing.ecosystem.144", "Preciso criar uma conta?", "Do I need an account?");
  register("landing.ecosystem.145", "Não para o uso básico do OrdaX OS pelo USB. A Conta OrdaX é o caminho para os serviços de identidade e recursos conectados que estiverem disponíveis. Entrar ou criar uma conta acontece nas páginas próprias, fora da demonstração.", "Not for basic OrdaX OS use from USB. OrdaX Account provides access to identity services and connected features as they become available. Sign-in and registration happen on their own pages, outside the demo.");
  register("landing.ecosystem.146", "Preciso estar sempre conectado?", "Do I always need to be online?");
  register("landing.ecosystem.147", "A aquisição inicial do sistema e o download de atualizações podem precisar de rede. Depois de uma versão verificada estar disponível no dispositivo, o sistema prevê inicialização offline. Recursos online continuam dependendo de conexão.", "Initial system acquisition and update downloads may require a network. Once a verified release is available on the device, the system supports offline startup. Online features still require a connection.");
  register("landing.ecosystem.148", "Já posso instalar no disco do computador?", "Can I install it on my computer drive yet?");
  register("landing.ecosystem.150", "Tudo o que aparece na demonstração está disponível?", "Is everything in the demo available?");
  register("landing.ecosystem.151", "A demonstração apresenta a experiência com dados fictícios, respostas de IA predefinidas e continuidade simulada. Aplicativos e recursos são liberados conforme a evolução de cada modo. Ela não cria conta, não executa modelos e não altera um dispositivo real.", "The demo presents the experience with fictional data, preset AI responses and simulated continuity. Apps and features are released as each mode evolves. It does not create an account, run models or change a real device.");
  register("landing.ecosystem.152", "OrdaX serve só para empresas?", "Is OrdaX only for businesses?");
  register("landing.ecosystem.153", "Não. Organizar arquivos, estudar, criar, planejar e desenvolver projetos também fazem parte da proposta. Spaces profissionais expandem a experiência para negócios e equipes, sem tornar uma empresa requisito para usar o sistema.", "No. Organizing files, studying, creating, planning and developing projects are also part of the experience. Professional Spaces extend it to businesses and teams without requiring a business to use the system.");
  register("landing.ecosystem.154", "IDEIAS ORGANIZAM REALIDADES", "IDEAS ORGANIZE REALITIES");
  register("landing.ecosystem.155", "O próximo espaço", "The next space");
  register("landing.ecosystem.156", "é o seu.", "is yours.");
  register("landing.ecosystem.157", "Conheça a experiência hoje. Acompanhe os caminhos para começar.", "Explore the experience today. Discover the ways to get started.");
  register("landing.ecosystem.158", "Preparação e downloads", "Preparation and downloads");
  register("download.distributionStatus", "DISTRIBUIÇÃO EM PREPARAÇÃO", "DISTRIBUTION IN PREPARATION");
  register("download.mediaRetirement", "O gravador próprio do OrdaX foi removido. A distribuição futura usará uma única imagem oficial completa, assinada e verificável, gravada com ferramenta externa como Rufus.", "The OrdaX-owned writer has been retired. Future distribution will use a single complete, signed and verifiable official image, written with an external tool such as Rufus.");
  register("download.imageNotAvailableDetails", "A imagem completa ainda não está disponível. O arquivo de bootstrap atual não é uma instalação completa e não deve ser gravado como se fosse o sistema pronto.", "The complete image is not available yet. The current bootstrap file is not a complete installation and must not be written as though it were the finished system.");
  register("download.publicationGate", "O download e a orientação de instalação serão publicados somente depois de a imagem, a inicialização UEFI, a integridade, a recuperação e a compatibilidade com diferentes capacidades de USB estarem comprovadas.", "The download and installation instructions will be published only after the image, UEFI startup, integrity, recovery and compatibility across USB capacities have been verified.");
  register("landing.ecosystem.159", "Já tem uma conta? Acesse a Conta OrdaX.", "Already have an account? Open OrdaX Account.");
  register("landing.ecosystem.160", "Um universo para sua vida e seu trabalho.", "A universe for your life and work.");
  register("landing.ecosystem.161", "Conta", "Account");

  // BEGIN GENERATED SURFACE COPY
  register("surface.c8c3ec3b054e", "OrdaX", "OrdaX");
  register("surface.224ea01e4a29", "Aura", "Aura");
  register("surface.67a12f4a2644", "Perfis profissionais", "Professional profiles");
  register("surface.70feed55e97f", "Loja", "Store");
  register("surface.1fdff273ce1e", "Entrar na conta", "Sign in to account");
  register("surface.a984b0db8c70", "Conectar conta", "Connect account");
  register("surface.fe4982c42f5f", "Inteligência", "Intelligence");
  register("surface.019b096ef090", "Editor 3D", "3D Editor");
  register("surface.180efe2ab526", "SEUS AMBIENTES, CONECTADOS", "YOUR ENVIRONMENTS, CONNECTED");
  register("surface.a308840fa486", "Seu trabalho, seus produtos e seus projetos em um lugar.", "Your work, products and projects in one place.");
  register("surface.daaa681c3048", "Criar novo espaço", "Create new space");
  register("surface.7743aeb4e682", "ESPAÇO EM USO", "SPACE IN USE");
  register("surface.84c0539f149a", "Abrir espaço", "Open Space");
  register("surface.0a1e5cf1617e", "Achegue-se", "Achegue-se");
  register("surface.40e49271ddad", "Operação", "Operation");
  register("surface.ddfe7700c37c", "Empresas, serviços e oportunidades locais.", "Local companies, services and opportunities.");
  register("surface.d2eb5402c79f", "Salvador · BA", "Salvador · BA");
  register("surface.3ca286d80e86", "Você + 8 pessoas", "You + 8 people");
  register("surface.06fd415dc5e1", "Usuários", "Users");
  register("surface.f3a24756e6cb", "↑ 18% no período", "↑ 18% this period");
  register("surface.009ab28fee18", "Empresas", "Companies");
  register("surface.0136fe3a75db", "↑ 24% no período", "↑ 24% this period");
  register("surface.07d0b754cc7c", "Solicitações", "Requests");
  register("surface.683685af5d25", "Para acompanhar", "To follow up");
  register("surface.eedb9699d23d", "Empresas aguardando revisão", "Companies awaiting review");
  register("surface.d633bc5eb238", "23 empresas precisam da sua atenção.", "23 companies need your attention.");
  register("surface.23c0ed4ee4a7", "Seus espaços", "Your spaces");
  register("surface.bd02b9a7d71d", "Todos", "All");
  register("surface.ad2c8ba9ac94", "Favoritos", "Favorites");
  register("surface.3068eba03d59", "Recentes", "Recent");
  register("surface.cb1b248516da", "Pizzaria", "Pizzeria");
  register("surface.fe02f48e2819", "Pizzaria Bella Napoli", "Pizzaria Bella Napoli");
  register("surface.5ffa64841719", "Sabor italiano no seu bairro.", "Italian flavor in your neighborhood.");
  register("surface.b2e9b96da04b", "Salvador · BA · Pituba", "Salvador · BA · Pituba");
  register("surface.5def8de73634", "Pedidos hoje", "Orders today");
  register("surface.27a5b3f6ee03", "↑ 12% no período", "↑ 12% this period");
  register("surface.524fb32d963b", "Mesas ocupadas", "Occupied tables");
  register("surface.d93205bc7d68", "8 / 12", "8 / 12");
  register("surface.d9f8409c1d63", "67% em uso", "67% in use");
  register("surface.3974e9d81102", "Faturamento hoje", "Revenue today");
  register("surface.54b834663c4a", "R$ 1.842", "R$ 1,842");
  register("surface.52bfe584a5fc", "Delivery", "Delivery");
  register("surface.ffe9dc8daa68", "Oficina 3D", "3D Workshop");
  register("surface.9857eaee0af6", "Do primeiro esboço ao objeto.", "From the first sketch to the object.");
  register("surface.d86393bc38de", "Pedidos", "Orders");
  register("surface.63d901571613", "↑ 33% no período", "↑ 33% this period");
  register("surface.332d6d25f725", "Impressoras", "Printers");
  register("surface.37896e32735f", "4 / 6", "4 / 6");
  register("surface.8fccd1a93d6a", "Modelos", "Models");
  register("surface.4ffd397d40f7", "Estúdio", "Studio");
  register("surface.1907fa10f537", "Criação", "Creation");
  register("surface.d022b9e58213", "Ideias que ganham forma.", "Ideas taking shape.");
  register("surface.066b5780b403", "Pessoas", "People");
  register("surface.a27ec31655b7", "No Space", "In the Space");
  register("surface.9186818c6a85", "Próximo encontro", "Next meeting");
  register("surface.fa2886e55e46", "Revisão de referências", "Reference review");
  register("surface.57651ede105c", "Projetos, código e ferramentas em um lugar.", "Projects, code and tools in one place.");
  register("surface.c59ed64c3fa6", "PRs abertos", "Open PRs");
  register("surface.3efde7a2f9d2", "Para revisar", "To review");
  register("surface.6a3fe8876b56", "Builds", "Builds");
  register("surface.5c5bd98e9e2c", "Em dia", "Up to date");
  register("surface.0634b39a62e1", "Última execução concluída", "Last run completed");
  register("surface.921c00753a99", "Outros espaços", "Other spaces");
  register("surface.7931ae1b8c6c", "OrdaX Site", "OrdaX Site");
  register("surface.fba62d9ba460", "Site institucional e experiências públicas.", "Corporate site and public experiences.");
  register("surface.4750d7502d99", "STLForge", "STLForge");
  register("surface.24b4b8ecc894", "Um catálogo para dar forma às ideias.", "A catalog to shape ideas.");
  register("surface.be3ad54f2f4a", "Seu ritmo. Seu espaço.", "Your pace. Your space.");
  register("surface.849fe8dc8c7c", "Projetos pessoais", "Personal projects");
  register("surface.4aed9debd0ca", "Ideias e experimentos no seu tempo.", "Ideas and experiments at your pace.");
  register("surface.b74b8eda2bee", "Seu contexto tem limites claros.", "Your context has clear boundaries.");
  register("surface.8bb3f54d3882", "Pessoas, ferramentas e permissões próprias em cada espaço.", "People, tools and permissions for each space.");
  register("surface.4169b9bc323d", "Ver privacidade", "View privacy");
  register("surface.9b99805faf33", "Disponível", "Available");
  register("surface.1df7d3084b40", "PLA preto abaixo do estoque mínimo.", "Black PLA below minimum stock.");
  register("surface.a50162d0cb13", "3 pedidos aguardando conclusão.", "3 orders awaiting completion.");
  register("surface.ddfbeb04d75a", "Ver análise completa", "View full analysis");
  register("surface.b1902f6f772d", "Atividade recente", "Recent activity");
  register("surface.6240cde90c92", "Ver todas", "View all");
  register("surface.cdaf3f27efa3", "Novo pedido #1083", "New order #1083");
  register("surface.dcc0af1d64f1", "Empresa aguardando revisão", "Company awaiting review");
  register("surface.c6bbe4df6cf3", "Impressão concluída", "Print completed");
  register("surface.c8916a9152f8", "Publicação concluída", "Publication completed");
  register("surface.9358a47fc9c8", "Novo modelo publicado", "New model published");
  register("surface.1f4c2326865b", "Modelos de espaços", "Space templates");
  register("surface.e30fbc949891", "Ver todos", "View all");
  register("surface.80013d92ad58", "Negócio local", "Local business");
  register("surface.02d9be75b85e", "E-commerce", "E-commerce");
  register("surface.639e98b23848", "Impressão 3D", "3D Printing");
  register("surface.f3fb2db6a10a", "Site / Plataforma", "Site / Platform");
  register("surface.a19efb971ab4", "Uso pessoal", "Personal use");
  register("surface.967bcf34a913", "Adicionar", "Add");
  register("surface.d03e41baf842", "Uso e limite de armazenamento indisponíveis.", "Storage usage and limit unavailable.");
  register("surface.477def827a83", "Seu trabalho, suas ferramentas e seus espaços. Tudo começa aqui.", "Your work, your tools and your spaces. Start here.");
  register("surface.b590d47ebe8d", "NO SEU RITMO", "AT YOUR OWN PACE");
  register("surface.66de043a87ff", "Um lugar para começar.", "A place to begin.");
  register("surface.4f4b2244ac0b", "E continuar.", "And pick up again.");
  register("surface.6d15f59df0d1", "Abra suas ferramentas, encontre seus arquivos", "Open your tools, find your files");
  register("surface.a50c93e7b420", "e dê espaço à próxima ideia.", "and make room for the next idea.");
  register("surface.e1a558cec483", "Loja e recursos", "Store and resources");
  register("surface.6af3ef6ba0a1", "Exemplo", "Example");
  register("surface.7d29239e60f5", "Planejado", "Planned");
  register("surface.49a586ddbb8a", "Rede e Wi-Fi", "Network and Wi-Fi");
  register("surface.ddcd378ecaa7", "Conexão, rede protegida e uso offline.", "Connection, secure networks and offline use.");
  register("surface.195c60bb2325", "Áudio", "Audio");
  register("surface.fb499a13e34a", "Escolha a saída de áudio e ajuste o volume.", "Choose audio output and adjust volume.");
  register("surface.3be6bb65bdfc", "Controles prontos · saída física requer validação", "Controls ready · physical output requires validation");
  register("surface.2d31efc9c2ed", "Tela", "Display");
  register("surface.1c84b52a82f2", "Ajuste o tamanho dos elementos e o brilho da tela.", "Adjust element size and display brightness.");
  register("surface.75b931baddfa", "Escala pronta · controles do monitor pendentes", "Scaling ready · monitor controls pending");
  register("surface.bd1f7a9a4d4b", "Teclado e idioma", "Keyboard and language");
  register("surface.4b891392f43c", "Escolha seu idioma e o layout do teclado.", "Choose your language and keyboard layout.");
  register("surface.409a3921ba1c", "Região, data e hora", "Region, date and time");
  register("surface.e99ebe90c820", "Defina seu fuso horário e formato de data.", "Set your time zone and date format.");
  register("surface.aab235a5acca", "Bateria e energia", "Battery and power");
  register("surface.ffe336c7d528", "Acompanhe a carga e escolha como usar a energia.", "Monitor battery charge and choose how to use power.");
  register("surface.5942b834a145", "USB, volumes, capacidade compartilhada e persistência.", "USB, volumes, shared capacity and persistence.");
  register("surface.f665bbe086cd", "Usuários e conta", "Users and account");
  register("surface.5e0107ac1f0d", "Gerencie o acesso ao dispositivo e à sua conta.", "Manage access to the device and your account.");
  register("surface.5497c43149ac", "Permissões por capacidade e fontes da Intelligence.", "Capability permissions and Intelligence sources.");
  register("surface.ba117bb5689f", "Segurança e recuperação", "Security and recovery");
  register("surface.228880350abc", "Sessão, imagem conhecida e caminho seguro de recuperação.", "Session, known image and a safe recovery path.");
  register("surface.a1f09a31ad36", "Atualizações", "Updates");
  register("surface.3674862c7599", "Consultar, verificar, preparar, ativar e recuperar.", "Check, verify, prepare, activate and recover.");
  register("surface.337d8f8e868f", "Acessibilidade", "Accessibility");
  register("surface.e194a887edf5", "Melhore a leitura e reduza as animações.", "Improve readability and reduce animation.");
  register("surface.a40f57d20fc5", "OrdaX USB", "OrdaX USB");
  register("surface.29a26f05617d", "Ajuste o tamanho da interface neste dispositivo. Controles físicos dependem do suporte do host.", "Adjust the interface size on this device. Physical controls depend on host support.");
  register("surface.aa5cb1b412a5", "Escala da interface", "Interface scale");
  register("surface.0e50627ed28c", "Ajuste a escala da interface neste dispositivo sem alterar o zoom do navegador. Automático considera a largura e a altura úteis; a escolha é local e não sincroniza com a Conta.", "Adjust the Surface scale on this device without changing browser zoom. Automatic considers both available width and height; this choice stays local and is not synced to Account.");
  register("surface.b803f24d52ed", "Automático", "Automatic");
  register("surface.c617f19e1a86", "Compacto", "Compact");
  register("surface.0758c00e6ea0", "Padrão", "Standard");
  register("surface.789b0f7fb962", "Confortável", "Comfortable");
  register("surface.45fbe99b103c", "Grande", "Large");
  register("surface.fd231bd3c557", "Saída do sistema e volume desta sessão.", "System output and volume for this session.");
  register("surface.83d0d814f360", "Continuidade entre dispositivos", "Continuity across devices");
  register("surface.a0e6c1e59152", "Escolha como seu trabalho acompanha você.", "Choose how your work follows you.");
  register("surface.7cfb945aa92e", "Contraste", "Contrast");
  register("surface.0b90a7cb184d", "Reforce separadores, texto secundário e foco dentro da Surface sem alterar o tema escolhido.", "Strengthen separators, secondary text, and focus inside the Surface without changing the selected theme.");
  register("surface.2d4b63464c38", "Reforçado", "Enhanced");
  register("surface.d6a1e793bc4c", "Movimento", "Motion");
  register("surface.bbcbcfd7d52d", "Reduza animações e transições não essenciais da Surface.", "Reduce non-essential Surface animations and transitions.");
  register("surface.381a60f991ae", "Reduzido", "Reduced");
  register("surface.243cf75e8126", "Tamanho do texto", "Text size");
  register("surface.c10ed19b4334", "Aumente a escala tipográfica da Surface sem alterar o zoom do navegador ou do sistema.", "Increase Surface text scale without changing browser or system zoom.");
  register("surface.539522d79385", "Muito grande", "Extra large");
  register("surface.ee70956e2d21", "Estado do sistema", "System status");
  register("surface.02f98a4621b2", "Continuidade", "Continuity");
  register("surface.ddfe38802540", "Arquivos recentes", "Recent files");
  register("surface.dff6624256ba", "Atividades", "Activity");
  register("surface.a802e71ee477", "Sincronização", "Sync");
  register("surface.5c9cb6831931", "Abrir meu perfil", "Open my profile");
  register("surface.921504f8b41f", "Expandir sidebar", "Expand sidebar");
  register("surface.c38f981d84e4", "Abrir área de trabalho", "Open desktop");
  register("surface.5d4a502a9f61", "Buscar espaços por nome, perfil ou local", "Search spaces by name, Profile or location");
  register("surface.eb9b2ff46c87", "Buscar espaços", "Search spaces");
  register("surface.e2489033d1b2", "Filtrar espaços", "Filter spaces");
  register("surface.669fdef01782", "Contexto dos espaços", "Space context");
  register("surface.e61fd5d70b8d", "Sua central OrdaX OS", "Your OrdaX OS home");
  register("surface.5f4754991bbc", "Intelligence contextual", "Contextual Intelligence");
  register("surface.e0459b8dc4cf", "Uma ideia, uma tarefa, um próximo passo…", "An idea, a task, a next step…");
  // END GENERATED SURFACE COPY
  STATIC_PAIRS.forEach(([ptBR, enUS], index) => {
    register(`static.${String(index + 1).padStart(4, "0")}`, ptBR, enUS);
  });
  Object.entries(SEMANTIC).forEach(([id, pair]) => register(id, pair[0], pair[1]));

  window.OrdaXPublicI18nCatalog = Object.freeze({
    schema: "prototype-ordax.public-site-localization/1",
    sourceLocale: SOURCE_LOCALE,
    supportedLocales: SUPPORTED_LOCALES,
    messages: Object.freeze({
      "pt-BR": Object.freeze(messages["pt-BR"]),
      "en-US": Object.freeze(messages["en-US"]),
    }),
    sourceIndex: Object.freeze(sourceIndex),
  });
})();
