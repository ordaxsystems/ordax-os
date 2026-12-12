import type { ComponentProps } from 'react';
import { Button } from '@/components/ui/button';
import { DesktopContent } from './desktop';
import { SurfaceErrorBoundary } from './error-boundary';
import { WindowResourceLoadError } from './window-resource-error.mjs';
import { useWebI18n } from './preferences-context';

// Modes/view changes never remount content. Only explicit error recovery does:
// the shared boundary remounts this window's content on retry, while a cached
// lazy-resource failure honestly offers a page reload instead.
export function WindowContent(props: ComponentProps<typeof DesktopContent>) {
  const { t } = useWebI18n();
  return <SurfaceErrorBoundary label={t('web.central.error.area.content')} fallback={(error, retry) => <div role="alert">
      <h2>{t('web.central.content.loadFailed')}</h2>
      <p className="service-state">{t('web.central.content.otherWindows')}</p>
      {error instanceof WindowResourceLoadError
        ? <><p className="service-state">{t('web.central.content.downloadFailed')}</p><Button variant="outline" onClick={() => window.location.reload()}>{t('web.central.content.reload')}</Button></>
        : <><p className="service-state">{t('web.central.content.retryNote')}</p><Button variant="outline" onClick={retry}>{t('settings.display.host.retry')}</Button></>}
    </div>}>
    <DesktopContent {...props}/>
  </SurfaceErrorBoundary>;
}
