import { Component, type ReactNode } from 'react'
import { Button, Result } from 'antd'

interface Props {
  panelId: string
  closable?: boolean
  onClose: (panelId: string) => void
  children: ReactNode
}

interface State {
  error: Error | null
}

export class PanelErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error(`[panel:${this.props.panelId}]`, error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <Result
        status="error"
        title="Este panel ha fallado"
        subTitle={this.state.error.message}
        extra={[
          <Button key="retry" onClick={() => this.setState({ error: null })}>
            Reintentar
          </Button>,
          this.props.closable === false ? null : (
            <Button key="close" type="primary" onClick={() => this.props.onClose(this.props.panelId)}>
              Cerrar panel
            </Button>
          ),
        ]}
      />
    )
  }
}
