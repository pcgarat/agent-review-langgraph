import React from 'react';
import { Button, Result } from 'antd';

interface Props {
  panelId: string;
  onClose: (panelId: string) => void;
  children: React.ReactNode;
}

interface State {
  error: Error | null;
}

/** Un fallo de un panel nunca debe tumbar el workspace entero. */
export class PanelErrorBoundary extends React.Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error(`[panel:${this.props.panelId}]`, error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <Result
        status="error"
        title="Este panel ha fallado"
        subTitle={this.state.error.message}
        extra={[
          <Button key="retry" onClick={() => this.setState({ error: null })}>
            Reintentar
          </Button>,
          <Button key="close" type="primary" onClick={() => this.props.onClose(this.props.panelId)}>
            Cerrar panel
          </Button>,
        ]}
      />
    );
  }
}
