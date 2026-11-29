import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api, type LlmSettings as LlmSettingsData, type LlmUpdate } from "../../api/client";
import { Button } from "../../components/ui/button";

export function LlmSettings() {
  const current = useQuery({ queryKey: ["llm"], queryFn: ({ signal }) => api.llm(signal) });
  if (current.isPending) return <p role="status">Einstellungen werden geladen …</p>;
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
  const models = useMutation({ mutationFn: (url: string) => api.llmModels(url) });
  const connection = useMutation({ mutationFn: (body: LlmUpdate) => api.testLlm(body) });
  const busy = save.isPending || models.isPending || connection.isPending;
  const missingChoice = data.provider && !data.choices.some(choice => choice.key === data.provider);
  const selectedUnavailable = Boolean(missingChoice && provider === data.provider);
  const orphanedModel = !provider && !data.provider && data.model;
  const devMissing = !missingChoice && !data.choices.some(choice => choice.key === "claude");
  const cannotSave = busy || selectedUnavailable || Boolean(orphanedModel);
  const payload: LlmUpdate = {
    provider,
    base_url: provider ? baseUrl || null : null,
    model: provider ? model || null : null,
    api_key: provider === "openai" ? apiKey || null : null,
  };
  const modelOptions = models.data?.models ?? [];

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!cannotSave) save.mutate(payload);
  }

  return <section className="llm-settings" aria-labelledby="llm-title">
    <p className="eyebrow">KPI-EXTRAKTION</p>
    <h1 id="llm-title">Sprachmodell einrichten</h1>
    <form onSubmit={submit}>
      <label htmlFor="provider">Anbieter</label>
      <select id="provider" name="provider" value={provider ?? ""} disabled={busy}
        onChange={event => {
          setProvider((event.target.value || null) as LlmUpdate["provider"]);
          connection.reset();
          models.reset();
          save.reset();
        }}>
        <option value="">Kein Modell</option>
        {missingChoice && <option value={data.provider!} disabled>Claude Code (gespeichert)</option>}
        {data.choices.map(choice => <option key={choice.key} value={choice.key}>{choice.label}</option>)}
      </select>
      {selectedUnavailable && <p role="alert">{data.reason}</p>}
      {devMissing && <p className="description">
        Claude Code ist nur mit <code>uv run fundterm --dev</code> verfügbar.
      </p>}
      {orphanedModel && <p role="alert">
        Für „{orphanedModel}“ ist kein Anbieter gespeichert. Wähle einen Anbieter und speichere.
      </p>}
      {provider === "claude" && <p>Modell {data.claude_model} · Aufwand {data.claude_effort}</p>}
      {provider === "openai" && <>
        <label htmlFor="base_url">Basis-URL</label>
        <input id="base_url" name="base_url" value={baseUrl} disabled={busy}
          placeholder="http://127.0.0.1:11434/v1" onChange={event => {
            setBaseUrl(event.target.value);
            models.reset();
            connection.reset();
            save.reset();
          }} />
        <label htmlFor="model">Modellname</label>
        {modelOptions.length > 0 ? (
          <select id="model" name="model" value={model} disabled={busy}
            onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }}>
            <option value="">Modell auswählen</option>
            {model && !modelOptions.includes(model) && <option value={model}>{model}</option>}
            {modelOptions.map(name => <option key={name} value={name}>{name}</option>)}
          </select>
        ) : (
          <input id="model" name="model" value={model} disabled={busy} placeholder="gpt-4.1-mini"
            onChange={event => { setModel(event.target.value); connection.reset(); save.reset(); }} />
        )}
        <Button type="button" disabled={busy} onClick={() => models.mutate(baseUrl)}>
          {models.isPending ? "Modelle werden geladen …" : "Modelle laden"}
        </Button>
        {models.isError && <p role="alert">{models.error.message} Gib den Modellnamen von Hand ein.</p>}
        {models.isSuccess && !modelOptions.length && <p role="status">
          Der Anbieter meldet keine Modelle. Gib den Modellnamen von Hand ein.
        </p>}
        <label htmlFor="api_key">API-Key (optional)</label>
        <input id="api_key" name="api_key" type="password" autoComplete="off" value={apiKey} disabled={busy}
          placeholder={data.has_api_key && baseUrl.trim() === (data.base_url ?? "") ? "Gespeichert" : ""}
          onChange={event => { setApiKey(event.target.value); connection.reset(); save.reset(); }} />
      </>}
      {provider && <Button type="button" disabled={busy || selectedUnavailable}
        onClick={() => connection.mutate(payload)}>
        {connection.isPending ? "Verbindung wird getestet …" : "Verbindung testen"}
      </Button>}
      {connection.isSuccess && <p role="status">Verbindung erfolgreich.</p>}
      {connection.isError && <p role="alert">{connection.error.message}</p>}
      {save.isError && <p role="alert">{save.error.message}</p>}
      {save.isSuccess && <p role="status">Gespeichert.</p>}
      <Button type="submit" disabled={cannotSave}>
        {save.isPending ? "Wird gespeichert …" : "Speichern"}
      </Button>
    </form>
  </section>;
}
