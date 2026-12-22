import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Btn } from './kit';

interface State {
  error: Error | null;
  componentStack: string | null;
  copied: boolean;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null, componentStack: null, copied: false };

  static getDerivedStateFromError(error: Error): Partial<State> {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('UI error', error.name, info.componentStack?.split('\n')[1]?.trim());
    this.setState({ componentStack: info.componentStack ?? null });
  }

  private copyDetails = () => {
    const err = this.state.error;
    if (!err) return;
    const payload = [
      `${err.name}: ${err.message}`,
      err.stack ?? '',
      this.state.componentStack ? `Component stack:${this.state.componentStack}` : '',
    ]
      .filter(Boolean)
      .join('\n\n');
    void navigator.clipboard?.writeText(payload);
    this.setState({ copied: true });
    window.setTimeout(() => this.setState({ copied: false }), 1500);
  };

  render() {
    if (this.state.error) {
      const msg = this.state.error.message || '';
      const isStaleChunk =
        msg.includes('Failed to fetch dynamically imported module') ||
        msg.includes('Importing a module script failed');
      return (
        <div className="mx-auto max-w-xl p-8">
          <div role="alert" className="rounded-panel border border-bad-border bg-white p-6 shadow-card">
            <h2 className="text-lg font-medium text-bad-ink">
              {isStaleChunk ? 'A newer version of the app was built' : 'This view ran into an unexpected error'}
            </h2>
            <p className="mt-1.5 text-sm text-ink-2">
              {isStaleChunk
                ? 'The page you had open referenced an older asset bundle. Reload to load the latest build.'
                : msg || 'An unexpected rendering error occurred. You can retry or copy the technical details.'}
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Btn
                size="sm"
                kind="primary"
                onClick={() => {
                  if (isStaleChunk) {
                    window.location.reload();
                  } else {
                    this.setState({ error: null, componentStack: null });
                  }
                }}
              >
                {isStaleChunk ? 'Reload page' : 'Try again'}
              </Btn>
              <Btn size="sm" kind="solid" onClick={this.copyDetails}>
                {this.state.copied ? 'Copied details' : 'Copy details'}
              </Btn>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
