import { Component, type ErrorInfo, type ReactNode } from 'react';
import { ErrorCard } from '@/components/ui';

interface State {
  error: Error | null;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('UI error', error.name, info.componentStack?.split('\n')[1]?.trim());
  }

  render() {
    if (this.state.error) {
      return (
        <div className="mx-auto max-w-xl p-8">
          <ErrorCard
            message="This page could not be shown. Your data is safe — try again."
            onRetry={() => this.setState({ error: null })}
            technical={this.state.error.name}
          />
        </div>
      );
    }
    return this.props.children;
  }
}
