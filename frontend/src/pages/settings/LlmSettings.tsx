import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../../api/client";
import { Button } from "../../components/ui/button";

export function LlmSettings() {
  const cache = useQueryClient();
  const current = useQuery({ queryKey: ["llm"], queryFn: ({ signal }) => api.llm(signal) });
  const [saved, setSaved] = useState("");
  const save = useMutation({
    mutationFn: (body: Parameters<typeof api.saveLlm>[0]) => api.saveLlm(body),
    onSuccess: (data) => {
      cache.setQueryData(["llm"], data);
      setSaved("Gespeichert.");
    },
  });

  if (current.isPending) return <p role="status">Einstellungen werden geladen …</p>;
  if (current.isError) return <p role="alert">{current.error.message}</p>;
  const data = current.data;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSaved("");
    save.mutate({
      provider: (String(form.get("provider") || "") || null) as "openai" | "claude" | null,
      base_url: String(form.get("base_url") || "") || null,
      model: String(form.get("model") || "") || null,
      api_key: String(form.get("api_key") || "") || null,
    });
  }

  return <section className="llm-settings" aria-labelledby="llm-title">
    <p className="eyebrow">KPI-EXTRAKTION</p>
    <h1 id="llm-title">Sprachmodell einrichten</h1>
    <p className="description">
      fundterm ruft ein Sprachmodell über einen OpenAI-kompatiblen Endpunkt auf. Für ein lokales
      Modell genügt eine laufende Ollama- oder llama-server-Instanz. Alternativ trägst du die
      Adresse und einen API-Key eines Anbieters wie OpenRouter ein.
    </p>
    <form onSubmit={submit}>
      <label htmlFor="provider">Anbieter</label>
      <select id="provider" name="provider" defaultValue={data.provider ?? ""}>
        <option value="">Kein Modell</option>
        {data.choices.map((choice) =>
          <option key={choice.key} value={choice.key}>{choice.label}</option>)}
      </select>
      <label htmlFor="base_url">Basis-URL</label>
      <input id="base_url" name="base_url" defaultValue={data.base_url ?? ""}
        placeholder="http://127.0.0.1:11434/v1" />
      <label htmlFor="model">Modellname</label>
      <input id="model" name="model" defaultValue={data.model ?? ""} placeholder="qwen3.5:9b" />
      <label htmlFor="api_key">API-Key (optional)</label>
      <input id="api_key" name="api_key" type="password" autoComplete="off"
        placeholder={data.has_api_key ? "Ein Key ist gespeichert. Leer lassen, um ihn zu behalten." : "Für lokale Modelle nicht nötig"} />
      <p className="description">Der Key wird nur lokal gespeichert und nie an die Oberfläche zurückgegeben.</p>
      {save.isError && <p role="alert">{save.error.message}</p>}
      {saved && <p role="status">{saved}</p>}
      <Button type="submit" disabled={save.isPending}>
        {save.isPending ? "Wird gespeichert …" : "Lokal speichern"}
      </Button>
    </form>
  </section>;
}
