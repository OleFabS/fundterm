// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { api, type LlmSettings as LlmSettingsData } from "../../api/client";
import { LlmSettings } from "./LlmSettings";

const settings: LlmSettingsData = {
  provider: null, base_url: null, model: null, has_api_key: false,
  available: false, reason: null, claude_model: "haiku", claude_effort: "low",
  choices: [{ key: "openai", label: "OpenAI-kompatibler Endpunkt" }],
};

it("keeps provider choices and refreshes KPI data after saving a model", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  const choices: LlmSettingsData["choices"] = [{ key: "claude", label: "Claude Code (nur Entwicklung)" }];
  const savedModel = { ...settings, provider: "claude", available: true, choices } as const;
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
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await act(async () => {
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

async function withSettings(
  data: LlmSettingsData, check: (container: HTMLDivElement) => Promise<void>,
) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  cache.setQueryData(["llm"], data);
  const container = document.createElement("div");
  const root = createRoot(container);
  try {
    await act(async () => {
      root.render(<QueryClientProvider client={cache}><LlmSettings /></QueryClientProvider>);
    });
    await check(container);
  } finally {
    await act(async () => root.unmount());
    cache.clear();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  }
}

it("shows unavailable Claude and blocks submitting the unchanged form", async () => {
  const save = vi.spyOn(api, "saveLlm");
  const reason = "Claude Code gespeichert, Server läuft ohne FUNDTERM_DEV=1.";
  await withSettings({ ...settings, provider: "claude", reason }, async container => {
    expect(container.querySelector('[role="alert"]')?.textContent).toBe(reason);
    expect(container.querySelector("select")?.value).toBe("claude");
    expect(container.querySelector("#model")).toBeNull();
    expect(container.querySelector<HTMLButtonElement>('button[type="submit"]')?.disabled).toBe(true);
    await act(async () => {
      container.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    });
    expect(save).not.toHaveBeenCalled();
  });
});

it("replaces the model text field with the endpoint's model list", async () => {
  const url = "https://models.example/v1";
  const list = vi.spyOn(api, "llmModels").mockResolvedValue({ models: ["first", "second"] });
  await withSettings({ ...settings, provider: "openai", base_url: url, model: "second" }, async container => {
    expect(container.querySelector("input#model")).not.toBeNull();
    await act(async () => {
      [...container.querySelectorAll("button")].find(button => button.textContent === "Modelle laden")!.click();
    });
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
    expect(list).toHaveBeenCalledWith(url);
    const select = container.querySelector<HTMLSelectElement>("select#model")!;
    expect(Array.from(select.options, item => item.value)).toEqual(["", "first", "second"]);
    expect(select.value).toBe("second");
  });
});

it("explains how to enable Claude Code and how to resolve an orphaned model", async () => {
  await withSettings({ ...settings, model: "Haiku 5.5 low" }, async container => {
    expect(container.textContent).toContain("Claude Code ist nur mit uv run fundterm --dev verfügbar.");
    expect(container.querySelector('[role="alert"]')?.textContent?.trim()).toBe(
      "Für „Haiku 5.5 low“ ist kein Anbieter gespeichert. Wähle einen Anbieter und speichere.",
    );
  });
});

it("hides the dev hint when Claude Code is offered", async () => {
  const choices: LlmSettingsData["choices"] = [
    ...settings.choices, { key: "claude", label: "Claude Code (nur Entwicklung)" },
  ];
  await withSettings({ ...settings, choices }, async container => {
    expect(container.textContent).not.toContain("--dev");
  });
});
