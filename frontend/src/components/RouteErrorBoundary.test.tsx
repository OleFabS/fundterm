// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, useLocation } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { RouteErrorBoundary } from "./RouteErrorBoundary";

function BrokenRoute(): never {
  throw new Error("Internal route error");
}

function RoutesUnderTest() {
  const location = useLocation();
  return <RouteErrorBoundary locationKey={location.key}>
    {location.pathname === "/" ? <h1>Startseite</h1> : <BrokenRoute />}
  </RouteErrorBoundary>;
}

it("shows a fallback after a render failure and recovers on navigation", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const container = document.createElement("div");
  document.body.append(container);
  const onCaughtError = vi.fn();
  const root = createRoot(container, { onCaughtError });

  try {
    await act(async () => {
      root.render(<MemoryRouter initialEntries={["/broken"]}><RoutesUnderTest /></MemoryRouter>);
    });
    expect(onCaughtError).toHaveBeenCalledOnce();
    expect(container.querySelector('[role="alert"]')?.textContent).toBe("Diese Seite konnte nicht angezeigt werden.");
    expect(container.textContent).not.toContain("Internal route error");

    await act(async () => container.querySelector("a")?.click());
    expect(container.querySelector('h1')?.textContent).toBe("Startseite");
  } finally {
    await act(async () => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  }
});
