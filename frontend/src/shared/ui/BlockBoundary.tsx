import { Component, type ErrorInfo, type ReactNode } from "react";
import { Alert, Button } from "antd";

interface Props { title?: string; minHeight?: number; children: ReactNode; }
interface State { error: Error | null; }

export class BlockBoundary extends Component<Props, State> {
  state: State = { error: null };
  static getDerivedStateFromError(error: Error): Partial<State> { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`[BlockBoundary${this.props.title ? ` · ${this.props.title}` : ""}] 渲染异常:`, error, info.componentStack);
  }
  private handleRetry = () => this.setState({ error: null });

  render() {
    const { title, minHeight, children } = this.props;
    if (this.state.error) {
      return (
        <div style={{ minHeight }} data-testid="block-boundary-error" data-block={title} role="alert">
          <Alert
            type="error" showIcon message={title ? `${title}加载失败` : "加载失败"}
            description="这一块渲染时出错，本页其他区块不受影响。请重试。"
            action={<Button size="small" data-testid="block-boundary-retry" onClick={this.handleRetry}>重试</Button>}
          />
        </div>
      );
    }
    return <div data-block={title}>{children}</div>;
  }
}
