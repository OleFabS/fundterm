// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { api, type LlmSettings as LlmSettingsData } from "../../api/client";
import { LlmSettings } from "./LlmSettings";

it("keeps provider choices and refreshes KPI data after saving a model", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  const choices: LlmSettingsData["choices"] = [{ key: "claude", label: "Claude Code (nur Entwicklung)" }];
  const savedModel = { provider: "claude", base_url: null, model: null, has_api_key: false } as const;
  cache.setQueryData<LlmSettingsData>(["llm"], { ...savedModel, provider: null, choices });
  cache.setQueryData(["kpis", "NFLX"], { llm_configured: false });
  const save = vi.spyOn(api, "saveLlm").mockResolvedValue(savedModel);
  const container = document.createElement("div");
  const root = createRoot(container);

  try {
    await act(async () => {
      root.render(<QueryClientProvider client={cache}><LlmSettings /></QueryClientProvider>);
    });
    await act(async () => {
      const select = container.querySelector("select")!;
      select.value = "claude";
      container.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      await vi.waitFor(() => expect(cache.getQueryState(["kpis", "NFLX"])?.isInvalidated).toBe(true));
      await new Promise(resolve => setTimeout(resolve, 0));
    });

    expect(save).toHaveBeenCalledWith({ provider: "claude", base_url: null, model: null, api_key: null });
    expect(container.querySelector('option[value="claude"]')?.textContent).toBe(choices[0].label);
    expect(container.querySelector('[role="status"]')?.textContent).toBe("Gespeichert.");
  } finally {
    await act(async () => root.unmount());
    cache.clear();
    save.mockRestore();
    vi.unstubAllGlobals();
  }
});
