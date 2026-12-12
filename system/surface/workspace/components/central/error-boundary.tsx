import { Component, Fragment, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';
import { useWebI18n } from './preferences-context';
import type { CentralTranslate } from './config';

type Props = {
  // Already-localized display fragment naming the region (e.g. t('web.central.error.area.central')).
  label: string;
  children: ReactNode;
  fallback?: (error: unknown, retry: () => void) => ReactNode;
  onError?: (error: unknown) => void;
};
type State = { failed: boolean; error: unknown; attempt: number };

// One boundary owner for every React region. A render failure stays inside
// its region: the fallback names the failure, and retry remounts only that
// subtree (attempt key), never the whole workspace. Callers whose failure
// cannot be retried in place (cached lazy resource, compact actions) pass a
// fallback that offers the honest recovery instead of a retry button.
class SurfaceErrorBoundaryView extends Component<Props & { t: CentralTranslate }, State> {
  state: State = { failed: false, error: null, attempt: 0 };
  static getDerivedStateFromError(error: unknown) { return { failed: true, error }; }
  componentDidCatch(error: unknown) { this.props.onError?.(error); }
  retry = () => { this.setState(previous => ({ failed: false, error: null, attempt: previous.attempt + 1 })); };
  render() {
    if (this.state.failed) {
      if (this.props.fallback) return this.props.fallback(this.state.error, this.retry);
      return <div role="alert">
        <h2>{this.props.t('web.central.error.loadFailed', { label: this.props.label })}</h2>
        <p className="service-state">{this.props.t('web.central.error.otherAreas')}</p>
        <Button variant="outline" onClick={this.retry}>{this.props.t('settings.display.host.retry')}</Button>
      </div>;
    }
    return <Fragment key={this.state.attempt}>{this.props.children}</Fragment>;
  }
}

// The class boundary cannot read hooks; the wrapper supplies the active
// locale translator (pt-BR fallback outside the preferences provider).
export function SurfaceErrorBoundary(props: Props) {
  const { t } = useWebI18n();
  return <SurfaceErrorBoundaryView {...props} t={t}/>;
}
