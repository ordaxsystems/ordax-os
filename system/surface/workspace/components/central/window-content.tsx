import type { ComponentProps } from 'react';
import { Button } from '@/components/ui/button';
import { DesktopContent } from './desktop';
import { SurfaceErrorBoundary } from './error-boundary';
import { WindowResourceLoadError } from './window-resource-error.mjs';

// Modes/view changes never remount content. Only explicit error recovery does:
// the shared boundary remounts this window's content on retry, while a cached
// lazy-resource failure honestly offers a page reload instead.
export function WindowContent(props: ComponentProps<typeof DesktopContent>) {
  return <SurfaceErrorBoundary label="este conteúdo" fallback={(error, retry) => <div role="alert">
      <h2>Não foi possível carregar este conteúdo.</h2>
      <p className="service-state">As outras janelas continuam disponíveis.</p>
      {error instanceof WindowResourceLoadError
        ? <><p className="service-state">O navegador não conseguiu baixar os arquivos necessários. Recarregar a página pode perder rascunhos não salvos.</p><Button variant="outline" onClick={() => window.location.reload()}>Recarregar página</Button></>
        : <><p className="service-state">Tentar novamente reinicia apenas o conteúdo desta janela.</p><Button variant="outline" onClick={retry}>Tentar novamente</Button></>}
    </div>}>
    <DesktopContent {...props}/>
  </SurfaceErrorBoundary>;
}
