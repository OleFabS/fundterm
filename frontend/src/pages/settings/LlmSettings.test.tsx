// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { api, type LlmSettings as LlmSettingsData } from "../../api/client";
import { LlmSettings } from "./LlmSettings";

const settings: LlmSettingsData = {
  provider: null, base_url: null, model: null, has_api_key: false,
  available: false, reason: null,
  choices: [{ key: "openai", label: "OpenAI-compatible endpoint" }],
};

it("keeps provider choices and refreshes KPI data after saving a model", async () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  const cache = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  const choices: LlmSettingsData["choices"] = [{ key: "openai", label: "OpenAI-compatible endpoint" }];
  const savedModel = { ...settings, provider: "openai", model: "qwen3", available: true, choices } as const;
  cache.setQueryData<LlmSettingsData>(["llm"], { ...savedModel, provider: null, model: null, choices });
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
      select.value = "openai";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await act(async () => {
      container.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      await vi.waitFor(() => expect(cache.getQueryState(["kpis", "NFLX"])?.isInvalidated).toBe(true));
      await new Promise(resolve => setTimeout(resolve, 0));
    });

    expect(save).toHaveBeenCalledWith({ provider: "openai", base_url: null, model: null, api_key: null });
    expect(container.querySelector('option[value="openai"]')?.textContent).toBe(choices[0].label);
    expect(container.querySelector('[role="status"]')?.textContent).toBe("Saved.");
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

it("replaces the model text field with the endpoint's model list", async () => {
  const url = "https://models.example/v1";
  const list = vi.spyOn(api, "llmModels").mockResolvedValue({ models: ["first", "second"] });
  await withSettings({ ...settings, provider: "openai", base_url: url, model: "second" }, async container => {
    expect(container.querySelector("input#model")).not.toBeNull();
    await act(async () => {
      [...container.querySelectorAll("button")].find(button => button.textContent === "Load models")!.click();
    });
    await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
    expect(list).toHaveBeenCalledWith(url, "openai");
    const select = container.querySelector<HTMLSelectElement>("select#model")!;
    expect(Array.from(select.options, item => item.value)).toEqual(["", "first", "second"]);
    expect(select.value).toBe("second");
  });
});

it("explains how to resolve an orphaned model", async () => {
  await withSettings({ ...settings, model: "gpt-5-mini" }, async container => {
    expect(container.querySelector('[role="alert"]')?.textContent?.trim()).toBe(
      "No provider is saved for “gpt-5-mini”. Choose a provider and save.",
    );
  });
});

it("renders Continue with ChatGPT when signed out and loads ChatGPT models when signed in", async () => {
  const choices: LlmSettingsData["choices"] = [
    { key: "chatgpt", label: "ChatGPT Subscription" },
    ...settings.choices,
  ];
  await withSettings({ ...settings, provider: "chatgpt", chatgpt_signed_in: false, choices }, async container => {
    const button = [...container.querySelectorAll("button")].find(
      item => item.textContent === "Continue with ChatGPT",
    );
    expect(button).toBeDefined();
    expect(container.querySelector("#model")).toBeNull();
  });

  const list = vi.spyOn(api, "llmModels").mockResolvedValue({ models: ["gpt-5", "gpt-5-mini"] });
  await withSettings(
    { ...settings, provider: "chatgpt", model: "gpt-5-mini", chatgpt_signed_in: true, choices },
    async container => {
      expect(container.textContent).toContain("Signed in with ChatGPT");
      await act(async () => {
        [...container.querySelectorAll("button")].find(item => item.textContent === "Load models")!.click();
      });
      await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
      expect(list).toHaveBeenCalledWith("", "chatgpt");
      const select = container.querySelector<HTMLSelectElement>("select#model")!;
      expect(Array.from(select.options, item => item.value)).toEqual(["", "gpt-5", "gpt-5-mini"]);
    },
  );
});

it("renders OpenRouter OAuth login and loads models for OpenRouter and Gemini", async () => {
  const choices: LlmSettingsData["choices"] = [
    { key: "openrouter", label: "OpenRouter" },
    { key: "gemini", label: "Google Gemini" },
    ...settings.choices,
  ];
  await withSettings({ ...settings, provider: "openrouter", openrouter_connected: false, choices }, async container => {
    const button = [...container.querySelectorAll("button")].find(
      item => item.textContent === "Continue with OpenRouter",
    );
    expect(button).toBeDefined();
  });

  const list = vi.spyOn(api, "llmModels").mockResolvedValue({
    models: ["google/gemini-2.5-flash-lite", "anthropic/claude-haiku-4-5"],
  });
  await withSettings(
    { ...settings, provider: "openrouter", model: "google/gemini-2.5-flash-lite", openrouter_connected: true, choices },
    async container => {
      expect(container.textContent).toContain("Connected to OpenRouter.");
      await act(async () => {
        [...container.querySelectorAll("button")].find(item => item.textContent === "Load models")!.click();
      });
      await act(async () => { await new Promise(resolve => setTimeout(resolve, 0)); });
      expect(list).toHaveBeenCalledWith("", "openrouter");
    },
  );
});
