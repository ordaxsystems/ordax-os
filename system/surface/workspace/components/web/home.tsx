import { ArrowUpRight, FolderKanban, Layers3, Monitor, ShieldCheck, Bell, ChevronDown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { AppTile, PanelHeading } from './primitives';
import { IntelligenceSurface } from '@/components/intelligence/surface';
import { getWebApp, webWorkspaceEntries, type WebAppId } from '@/lib/web/model';

export function WorkspaceHome({ onOpen, onLauncher }: { onOpen: (id: WebAppId) => void; onLauncher: () => void }) {
  return <div className="web-home">
    <header className="web-welcome">
      <div>
        <span className="web-overline">SEU AMBIENTE DE TRABALHO</span>
        <h1>Bem-vindo ao seu OrdaX.</h1>
        <p>Acesse os recursos do navegador e consulte os serviços conectados em um só lugar.</p>
      </div>
      <Button variant="outline" className="web-home-space" onClick={() => onOpen('spaces')}>
        <Layers3 aria-hidden="true"/><span>Sem Space ativo</span><ChevronDown aria-hidden="true"/>
      </Button>
    </header>

    <div className="web-home-overview">
      <section className="web-home-ai" aria-label="Intelligence no Início">
        <IntelligenceSurface presentation="compact" onExpand={() => onOpen('assistant')}/>
      </section>
      <section className="web-home-environment" aria-label="Seu ambiente">
        <h2>Seu ambiente</h2>
        <p>Contextos, aparência e preferências.</p>
        <div className="web-environment-actions">
          <Button variant="ghost" onClick={() => onOpen('spaces')}>
            <Layers3 aria-hidden="true"/><strong>Spaces</strong><small>Não conectado</small>
          </Button>
          <Button variant="ghost" onClick={() => onOpen('settings')}>
            <Monitor aria-hidden="true"/><strong>Aparência</strong><small>Nesta sessão</small>
          </Button>
          <Button variant="ghost" asChild>
            <a href="/conta/" target="_blank" rel="noopener noreferrer"><ShieldCheck aria-hidden="true"/><strong>Minha conta</strong><small>Gerenciar perfil</small><span className="sr-only"> — abre em nova aba</span></a>
          </Button>
        </div>
        <Button variant="ghost" className="web-environment-settings" onClick={() => onOpen('settings')}>
          Ajustes do ambiente <ArrowUpRight aria-hidden="true"/>
        </Button>
      </section>
    </div>

    <section className="web-featured" aria-label="Recursos do ambiente">
      <PanelHeading title="Recursos do ambiente" onOpen={onLauncher}/>
      <div className="web-featured-apps">
        {webWorkspaceEntries.map(app => <AppTile key={app.id} id={app.id} onOpen={onOpen}/>)}
      </div>
    </section>

    <div className="web-home-continuity">
      <section className="web-recent" aria-label="Projetos recentes">
        <PanelHeading title="Continue de onde parou" onOpen={() => onOpen('projects')}/>
        <div className="web-recent-empty">
          <FolderKanban aria-hidden="true"/>
          <div><h3>Seu próximo projeto começa aqui.</h3><p>{getWebApp('projects').service}</p></div>
          <Button variant="ghost" size="icon" title="Abrir Projetos" aria-label="Abrir Projetos" onClick={() => onOpen('projects')}><ArrowUpRight aria-hidden="true"/></Button>
        </div>
      </section>
      <section className="web-home-activity" aria-label="Atividade do ambiente">
        <PanelHeading title="Atividade" onOpen={() => onOpen('activity')}/>
        <div className="web-activity-empty"><Bell aria-hidden="true"/><p>{getWebApp('activity').service}</p></div>
      </section>
    </div>
  </div>;
}
