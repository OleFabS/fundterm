import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import { tickerInput, validTicker, type ChartSetup } from "./chartData";
import { applyTemplate } from "./chartTemplates";

export function TemplateControls({ setup, apply }: { setup: ChartSetup; apply: (setup: ChartSetup) => void }) {
  const [name, setName] = useState("");
  const [templateName, setTemplateName] = useState("");
  const [target, setTarget] = useState("");
  const cache = useQueryClient();
  const templates = useQuery({
    queryKey: ["chart-templates"], queryFn: ({ signal }) => api.chartTemplates(signal),
  });
  const save = useMutation({
    mutationFn: api.saveChartTemplate,
    onSuccess: template => {
      setTemplateName(template.name);
      void cache.invalidateQueries({ queryKey: ["chart-templates"] });
    },
  });
  const selected = templates.data?.find(template => template.name === templateName);
  const ticker = tickerInput(target);
  const validTarget = validTicker(ticker);

  function store(event: FormEvent) {
    event.preventDefault();
    if (name.trim() && setup.tickers.length && setup.selections.length) save.mutate({ name, setup });
  }

  return <section className="builder-controls" aria-labelledby="builder-templates">
    <h2 id="builder-templates">Vorlagen</h2>
    <form className="builder-fields" onSubmit={store}>
      <label>Vorlagenname <input value={name} onChange={event => setName(event.target.value)} maxLength={80} /></label>
      <button className="control" disabled={!name.trim() || !setup.tickers.length || !setup.selections.length || save.isPending}>
        {templates.data?.some(template => template.name === name.trim()) ? "Vorlage aktualisieren" : "Vorlage speichern"}
      </button>
      {save.isSuccess && <small role="status">Vorlage gespeichert.</small>}
      {save.isError && <small role="alert">{save.error.message}</small>}
    </form>
    {templates.isError && <p role="alert">{templates.error.message}</p>}
    {!!templates.data?.length && <div className="builder-fields">
      <label>Gespeicherte Vorlage <select value={templateName} onChange={event => setTemplateName(event.target.value)}>
        <option value="">Vorlage auswählen</option>
        {templates.data.map(template => <option key={template.name}>{template.name}</option>)}
      </select></label>
      <button type="button" className="control" disabled={!selected} onClick={() => selected && apply(applyTemplate(selected))}>Vorlage laden</button>
      <label>Anderer Ticker <input value={target} onChange={event => setTarget(event.target.value)} maxLength={16} /></label>
      <button type="button" className="control" disabled={!selected || !validTarget} onClick={() => selected && apply(applyTemplate(selected, ticker))}>
        Auf Firma anwenden
      </button>
    </div>}
  </section>;
}
