import { copy } from "../text";
import { Component, type ReactNode } from "react";
import { Link } from "react-router-dom";

type Props = { locationKey: string; children: ReactNode };
type State = { locationKey: string; failed: boolean };

export class RouteErrorBoundary extends Component<Props, State> {
  state: State = { locationKey: this.props.locationKey, failed: false };

  static getDerivedStateFromProps({ locationKey }: Props, state: State): State | null {
    return locationKey === state.locationKey ? null : { locationKey, failed: false };
  }

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;

    return <section>
      <h1 role="alert">{copy.thisPageCouldNotBeDisplayed}</h1>
      <Link className="control" to="/">{copy.backToHome}</Link>
    </section>;
  }
}
