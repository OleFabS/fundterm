import { copy } from "../../text";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import {
  api,
  type LlmProviderKey,
  type LlmSettings as LlmSettingsData,
  type LlmUpdate,
} from "../../api/client";
import { Button } from "../../components/ui/button";
import { ChatGptLogin } from "./ChatGptLogin";
import { OpenRouterLogin } from "./OpenRouterLogin";

export function LlmSettings() {
  const current = useQuery({ queryKey: ["llm"], queryFn: ({ signal }) => api.llm(signal) });
  if (current.isPending) return <p role="status">{copy.loadingSettings}</p>;
  if (current.isError) return <p role="alert">{current.error.message}</p>;
  return <SettingsForm data={current.data} />;
}

function SettingsForm({ data }: { data: LlmSettingsData }) {
  const cache = useQueryClient();
  const [provider, setProvider] = useState<LlmUpdate["provider"]>(data.provider);
  const [baseUrl, setBaseUrl] = useState(data.base_url ?? "");
  const [model, setModel] = useState(data.model ?? "");
  const [apiKey, setApiKey] = useState("");
  const save = useMutation({
    mutationFn: (body: LlmUpdate) => api.saveLlm(body),
    onSuccess: (settings) => {
      cache.setQueryData(["llm"], settings);
      void cache.invalidateQueries({ queryKey: ["kpis"] });
      setApiKey("");
    },
  });
  const models = useMutation({
    mutationFn: (request: { baseUrl: string; provider: Exclude<LlmProviderKey, "claude"> }) =>
      api.llmModels(request.baseUrl, request.provider),
  });
  const connection = useMutation({ mutationFn: (body: LlmUpdate) => api.testLlm(body) });
  const busy = save.isPending || models.isPending || connection.isPending;
  const missingChoice = data.provider && !data.choices.some(choice => choice.key === data.provider);
  const selectedUnavailable = Boolean(missingChoice && provider === data.provider);
  const orphanedModel = !provider && !data.provider && data.model;
  const devMissing = !missingChoice && !data.choices.some(choice => choice.key === "claude");
  const cannotSave = busy || selectedUnavailable || Boolean(orphanedModel);
  const chatGptSignedIn = Boolean(data.chatgpt_signed_in);
  const openRouterConnected = Boolean(data.openrouter_connected);
  const searchParams = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
  const chatGptStatus = searchParams?.get("chatgpt") ?? null;
  const openRouterStatus = searchParams?.get("openrouter") ?? null;
  const usesApiKey = provider === "openai" || provider === "gemini" || provider === "anthropic";
  const payload: LlmUpdate = {
    provider,
    base_url: provider === "openai" ? baseUrl || null : null,
    model: provider && provider !== "claude" ? model || null : null,
    api_key: usesApiKey ? apiKey || null : null,
  };
  const modelOptions = models.data?.models ?? [];

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!cannotSave) save.mutate(payload);
  }

  return <section className="llm-settings" aria-labelledby="llm-title">
    <p className="eyebrow">{copy.kpiExtraction}</p>
    <h1 id="llm-title">{copy.configureLanguageModel}</h1>
    <form onSubmit={submit}>
      <label htmlFor="provider">{copy.provider}</label>
      <select id="provider" name="provider" value={provider ?? ""} disabled={busy}
        onChange={event => {
          setProvider((event.target.value || null) as LlmUpdate["provider"]);
          connection.reset();
          models.reset();
          save.reset();
        }}>
        <option value="">{copy.noModel}</option>
        {missingChoice && <option value={data.provider!} disabled>{copy.claudeCodeSaved}</option>}
        {data.choices.map(choice => <option key={choice.key} value={choice.key}>{choice.label}</option>)}
      </select>
      {selectedUnavailable && <p role="alert">{data.reason}</p>}
      {devMissing && <p className="description">
 {copy.claudeCodeIsAvailableWhenYouRun} <code>uv run fundterm --dev</code>.
      </p>}
      {orphanedModel && <p role="alert">
 {copy.noProviderIsSavedFor}{orphanedModel}{copy.chooseAProviderAndSave}
      </p>}
      {provider === "claude" && <p>{copy.model} {data.claude_model} · {copy.effort} {data.claude_effort}</p>}
      {provider === "chatgpt" && <>
        {chatGptStatus === "connected" && <p role="status">{copy.chatgptConnected}</p>}
        {chatGptStatus === "error" && <p role="alert">{copy.chatgptSignInFailed}</p>}
        <ChatGptLogin signedIn={chatGptSignedIn} disabled={busy} />
        {chatGptSignedIn && <>
          <label htmlFor="model">{copy.modelName}</label>
          {modelOptions.length > 0 ? (
            <select id="model" name="model" value={model} disabled={busy}
              onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }}>
              <option value="">{copy.selectAModel}</option>
              {model && !modelOptions.includes(model) && <option value={model}>{model}</option>}
              {modelOptions.map(name => <option key={name} value={name}>{name}</option>)}
            </select>
          ) : (
            <input id="model" name="model" value={model} disabled={busy} placeholder="gpt-5-mini"
              onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }} />
          )}
          <Button type="button" disabled={busy} onClick={() => models.mutate({ baseUrl: "", provider: "chatgpt" })}>
            {models.isPending ? copy.loadingModels : copy.loadModels}
          </Button>
          {models.isError && <p role="alert">{models.error.message} {copy.enterTheModelNameManually}</p>}
          {models.isSuccess && !modelOptions.length && <p role="status">
            {copy.theProviderReturnedNoModelsEnterTheModelNameManually}
          </p>}
        </>}
      </>}
      {provider === "openrouter" && <>
        {openRouterStatus === "connected" && <p role="status">{copy.openrouterConnected}</p>}
        {openRouterStatus === "error" && <p role="alert">{copy.openrouterSignInFailed}</p>}
        <OpenRouterLogin connected={openRouterConnected} disabled={busy} />
        <label htmlFor="model">{copy.modelName}</label>
        {modelOptions.length > 0 ? (
          <select id="model" name="model" value={model} disabled={busy}
            onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }}>
            <option value="">{copy.selectAModel}</option>
            {model && !modelOptions.includes(model) && <option value={model}>{model}</option>}
            {modelOptions.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        ) : (
          <input id="model" name="model" value={model} disabled={busy} placeholder="google/gemini-2.5-flash-lite"
            onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }} />
        )}
        <Button type="button" disabled={busy} onClick={() => models.mutate({ baseUrl: "", provider: "openrouter" })}>
          {models.isPending ? copy.loadingModels : copy.loadModels}
        </Button>
        {models.isError && <p role="alert">{models.error.message} {copy.enterTheModelNameManually}</p>}
        {models.isSuccess && !modelOptions.length && <p role="status">
          {copy.theProviderReturnedNoModelsEnterTheModelNameManually}
        </p>}
      </>}
      {(provider === "gemini" || provider === "anthropic") && <>
        <p className="description">
          {provider === "gemini" ? copy.geminiApiKeyHint : copy.anthropicApiKeyHint}
        </p>
        <label htmlFor="api_key">{copy.apiKey}</label>
        <input id="api_key" name="api_key" type="password" autoComplete="off" value={apiKey} disabled={busy}
          placeholder={data.has_api_key && data.provider === provider ? copy.saved : ""}
          onChange={event => { setApiKey(event.target.value); connection.reset(); save.reset(); }} />
        <label htmlFor="model">{copy.modelName}</label>
        {modelOptions.length > 0 ? (
          <select id="model" name="model" value={model} disabled={busy}
            onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }}>
            <option value="">{copy.selectAModel}</option>
            {model && !modelOptions.includes(model) && <option value={model}>{model}</option>}
            {modelOptions.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        ) : (
          <input id="model" name="model" value={model} disabled={busy}
            placeholder={provider === "gemini" ? "gemini-2.5-flash-lite" : "claude-haiku-4-5"}
            onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }} />
        )}
        <Button type="button" disabled={busy} onClick={() => models.mutate({ baseUrl: "", provider })}>
          {models.isPending ? copy.loadingModels : copy.loadModels}
        </Button>
        {models.isError && <p role="alert">{models.error.message} {copy.enterTheModelNameManually}</p>}
        {models.isSuccess && !modelOptions.length && <p role="status">
          {copy.theProviderReturnedNoModelsEnterTheModelNameManually}
        </p>}
      </>}
      {provider === "openai" && <>
        <label htmlFor="base_url">{copy.baseUrl}</label>
        <input id="base_url" name="base_url" value={baseUrl} disabled={busy}
          placeholder="http://127.0.0.1:11434/v1" onChange={event => {
            setBaseUrl(event.target.value);
            models.reset();
            connection.reset();
            save.reset();
          }} />
        <label htmlFor="model">{copy.modelName}</label>
        {modelOptions.length > 0 ? (
          <select id="model" name="model" value={model} disabled={busy}
            onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }}>
            <option value="">{copy.selectAModel}</option>
            {model && !modelOptions.includes(model) && <option value={model}>{model}</option>}
            {modelOptions.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        ) : (
          <input id="model" name="model" value={model} disabled={busy} placeholder="gpt-4.1-mini"
            onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }} />
        )}
        <Button type="button" disabled={busy} onClick={() => models.mutate({ baseUrl, provider: "openai" })}>
          {models.isPending ? copy.loadingModels : copy.loadModels}
        </Button>
        {models.isError && <p role="alert">{models.error.message} {copy.enterTheModelNameManually}</p>}
        {models.isSuccess && !modelOptions.length && <p role="status">
 {copy.theProviderReturnedNoModelsEnterTheModelNameManually}
        </p>}
        <label htmlFor="api_key">{copy.apiKeyOptional}</label>
        <input id="api_key" name="api_key" type="password" autoComplete="off" value={apiKey} disabled={busy}
          placeholder={data.has_api_key && baseUrl.trim() === (data.base_url ?? "") ? copy.saved : ""}
          onChange={event => { setApiKey(event.target.value); connection.reset(); save.reset(); }} />
      </>}
      {provider && <Button type="button" disabled={busy || selectedUnavailable}
        onClick={() => connection.mutate(payload)}>
        {connection.isPending ? copy.testingConnection : copy.testConnection}
      </Button>}
      {connection.isSuccess && <p role="status">{copy.connectionSuccessful}</p>}
      {connection.isError && <p role="alert">{connection.error.message}</p>}
      {save.isError && <p role="alert">{save.error.message}</p>}
      {save.isSuccess && <p role="status">{copy.savedMessage}</p>}
      <Button type="submit" disabled={cannotSave}>
        {save.isPending ? copy.saving : copy.save}
      </Button>
    </form>
  </section>;
}
