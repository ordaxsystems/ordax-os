import { Component, Fragment, type ReactNode } from 'react';
import { Button } from '@/components/ui/button';

type Props = {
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
export class SurfaceErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, error: null, attempt: 0 };
  static getDerivedStateFromError(error: unknown) { return { failed: true, error }; }
  componentDidCatch(error: unknown) { this.props.onError?.(error); }
  retry = () => { this.setState(previous => ({ failed: false, error: null, attempt: previous.attempt + 1 })); };
  render() {
    if (this.state.failed) {
      if (this.props.fallback) return this.props.fallback(this.state.error, this.retry);
      return <div role="alert">
        <h2>Não foi possível carregar {this.props.label}.</h2>
        <p className="service-state">As outras áreas continuam disponíveis. Tentar novamente reinicia apenas esta área.</p>
        <Button variant="outline" onClick={this.retry}>Tentar novamente</Button>
      </div>;
    }
    return <Fragment key={this.state.attempt}>{this.props.children}</Fragment>;
  }
}
