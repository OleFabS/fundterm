// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  REVALIDATE_POLL_MS,
  revalidateInterval,
  RevalidationBar,
  useCompanyRevalidating,
} from "./RevalidationBar";

function Probe({ ticker }: { ticker: string }) {
  const active = useCompanyRevalidating(ticker);
  return <RevalidationBar active={active} />;
}

describe("RevalidationBar", () => {
  it("polls only while refreshing is true", () => {
    expect(revalidateInterval({ state: { data: { refreshing: true } } })).toBe(REVALIDATE_POLL_MS);
    expect(revalidateInterval({ state: { data: { refreshing: false } } })).toBe(false);
    expect(revalidateInterval({ state: { data: undefined } })).toBe(false);
  });

  it("renders subtle status bar only while a ticker query is revalidating", () => {
    const client = new QueryClient();
    client.setQueryData(["company", "NVDA"], { ticker: "NVDA", stale: true, refreshing: false });
    client.setQueryData(["prices", "NVDA"], { stale: true, refreshing: true, points: [] });

    const container = document.createElement("div");
    const root = createRoot(container);
    act(() => {
      root.render(
        <QueryClientProvider client={client}>
          <Probe ticker="NVDA" />
        </QueryClientProvider>,
      );
    });

    const status = container.querySelector('[role="status"]');
    expect(status?.textContent).toContain("Checking for new data");

    act(() => {
      client.setQueryData(["prices", "NVDA"], { stale: false, refreshing: false, points: [] });
    });

    expect(container.querySelector('[role="status"]')).toBeNull();
    act(() => root.unmount());
  });
});
