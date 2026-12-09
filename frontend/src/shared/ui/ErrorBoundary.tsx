import { Component, type ErrorInfo, type ReactNode } from "react";
import { Button, Result } from "antd";

interface Props {
  children: ReactNode;
  resetKey?: string;
  fallback?: (error: Error, reset: () => void) => ReactNode;
}
interface State { error: Error | null; }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };
  static getDerivedStateFromError(error: Error): State { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) { console.error("[ErrorBoundary] 渲染异常:", error, info.componentStack); }
  componentDidUpdate(prevProps: Props) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }
  private handleReset = () => this.setState({ error: null });

  render() {
    if (!this.state.error) return this.props.children;
    if (this.props.fallback) return this.props.fallback(this.state.error, this.handleReset);
    return (
      <Result
        status="error" title="页面渲染出错" subTitle={this.state.error.message || "组件渲染发生异常，请重试"}
        extra={<><Button type="primary" onClick={this.handleReset}>重试</Button><Button onClick={() => window.location.assign("/")}>返回首页</Button></>}
      />
    );
  }
}
