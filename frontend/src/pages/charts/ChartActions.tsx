import { Download, X } from "lucide-react";
import { copy } from "../../text";
import { useEffect, useMemo, useRef, useState } from "react";
import type { ChartData } from "./chartData";
import { activeChartTheme, download, exportPng, exportSvg } from "./chartExport";
import { defaultExportSettings, exportSettings, maxDimension, minDimension, pngSize, type ExportSettings } from "./chartExportSettings";

type ChartProps = { data: ChartData; title: string; tickers: string[] };
const presets = [
  ["1200×675", 1200, 675], ["1080×1080", 1080, 1080], ["1200×627", 1200, 627], ["1280×720", 1280, 720],
] as const;

export function ChartActions(props: ChartProps) {
  const [open, setOpen] = useState(false);
  return <>
    <button className="control" type="button" onClick={() => setOpen(true)} disabled={
      !props.data.lines.some(line => !line.display?.hidden && line.points.some(point => point?.value != null))
    }><Download className="h-3.5 w-3.5" aria-hidden="true" />{copy.download}</button>
    {open && <ChartExportDialog {...props} close={() => setOpen(false)} />}
  </>;
}

function ChartExportDialog({ data, title, tickers, close }: ChartProps & { close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const theme = activeChartTheme();
  const defaultLabelColor = theme === "dark" ? "#fafafa" : "#09090b";
  const [settings, setSettings] = useState(defaultExportSettings);
  const [preset, setPreset] = useState<string>(presets[0][0]);
  const [customTitle, setTitle] = useState("");
  const [customColor, setCustomColor] = useState(false);
  const [color, setColor] = useState(defaultLabelColor);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [format, setFormat] = useState<"png" | "svg">("png");

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  const imageTitle = customTitle.trim() || title;
  const preview = useMemo(() => {
    try {
      const image = exportSettings({ ...settings, labelColor: customColor ? color : "" });
      const svg = exportSvg(data, imageTitle, tickers, image, theme);
      return { image, svg, error: "" };
    } catch (error) {
      return { image: null, svg: "", error: error instanceof Error ? error.message : copy.couldNotCreatePreview };
    }
  }, [data, imageTitle, tickers, settings, customColor, color, theme]);

  function update(patch: Partial<ExportSettings>) {
    setSettings(current => ({ ...current, ...patch }));
    setMessage("");
  }

  function reset() {
    setSettings(defaultExportSettings);
    setPreset(presets[0][0]);
    setTitle("");
    setColor(defaultLabelColor);
    setCustomColor(false);
    setFormat("png");
    setMessage("");
  }

  async function run(action: "png" | "svg" | "clipboard") {
    if (!preview.image) return;
    setBusy(true);
    setMessage("");
    try {
      if (action === "svg") {
        download(new Blob([preview.svg], { type: "image/svg+xml" }), "svg");
      } else if (action === "clipboard") {
        if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") {
          throw new Error(copy.thisBrowserDoesNotSupportCopyingImagesToTheClipboard);
        }
        await navigator.clipboard.write([new ClipboardItem({
          "image/png": exportPng(data, imageTitle, tickers, preview.image, theme),
        })]);
        setMessage(copy.imageCopied);
      } else {
        download(await exportPng(data, imageTitle, tickers, preview.image, theme), "png");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : copy.exportFailed);
    } finally {
      setBusy(false);
    }
  }

  const size = preview.image ? pngSize(preview.image) : null;
  return <dialog ref={dialog} onClose={close} className="chart-export-dialog" aria-labelledby="chart-export-title">
    <header>
      <h2 id="chart-export-title">{copy.exportChart}</h2>
      <button className="control" type="button" aria-label={copy.closeExportDialog} onClick={() => dialog.current?.close()}><X className="h-3.5 w-3.5" aria-hidden="true" /></button>
    </header>
    <div className="chart-export-body">
      <div className="chart-export-controls">
        <label className="chart-export-title">{copy.imageTitle}
          <input value={customTitle} placeholder={title} maxLength={140} onChange={event => setTitle(event.target.value)} />
        </label>
        <div className="chart-export-row">
          <label><input type="checkbox" checked={settings.showTitle} onChange={event => update({ showTitle: event.target.checked })} /> {copy.showTitle}</label>
          <label><input type="checkbox" checked={settings.showLegend} onChange={event => update({ showLegend: event.target.checked })} /> {copy.showLegend}</label>
        </div>
        <fieldset>
          <legend>{copy.imageSize}</legend>
          <div className="segmented">
            <button type="button" className="control" aria-pressed={preset === "custom"} onClick={() => setPreset("custom")}>{copy.custom}</button>
            {presets.map(([name, width, height]) => <button key={name} type="button" className="control" aria-pressed={preset === name}
              onClick={() => { setPreset(name); update({ width, height }); }}>{name}</button>)}
          </div>
          <div className="chart-export-row">
            <label>{copy.widthPx} <input type="number" min={minDimension} max={maxDimension} disabled={preset !== "custom"}
              value={settings.width || ""} onChange={event => update({ width: Number(event.target.value) })} /></label>
            <label>{copy.heightPx} <input type="number" min={minDimension} max={maxDimension} disabled={preset !== "custom"}
              value={settings.height || ""} onChange={event => update({ height: Number(event.target.value) })} /></label>
          </div>
        </fieldset>
        <fieldset>
          <legend>{copy.resolution}</legend>
          <div className="chart-export-row">{([1, 2, 3] as const).map(resolution =>
            <label key={resolution}><input type="radio" name="chart-resolution" value={resolution}
              checked={settings.resolution === resolution} onChange={() => update({ resolution })} /> {resolution}×</label>,
          )}</div>
          {size && <small>PNG {size.width} × {size.height} px</small>}
        </fieldset>
        <label className="chart-export-title">{copy.valueLabelSize} {settings.labelSize} px
          <input type="range" min="8" max="16" value={settings.labelSize} aria-label={copy.valueLabelSizeLabel}
            onChange={event => update({ labelSize: Number(event.target.value) })} />
        </label>
        <div className="chart-export-row">
          <label><input type="checkbox" checked={!customColor} onChange={event => setCustomColor(!event.target.checked)} /> {copy.automaticLabelColor}</label>
          <input type="color" aria-label={copy.valueLabelColor} disabled={!customColor} value={color}
            onChange={event => setColor(event.target.value)} />
        </div>
        <div className="chart-export-row">
          <button type="button" className="control" onClick={reset} disabled={busy}>{copy.reset}</button>
          <button type="button" className="control" onClick={() => void run("clipboard")} disabled={busy || !preview.image}>{copy.copyToClipboard}</button>
        </div>
        <div className="chart-export-row">
          <label>{copy.format} <select value={format} onChange={event => setFormat(event.target.value as typeof format)}>
            <option value="png">PNG</option><option value="svg">SVG</option>
          </select></label>
          <button type="button" className="control" onClick={() => void run(format)} disabled={busy || !preview.image}>{copy.export}</button>
        </div>
        {message && <p role="status">{message}</p>}
      </div>
      <div className="chart-export-preview">
        {preview.svg ? <img alt={copy.exportPreview} src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(preview.svg)}`} />
          : <p role="status">{preview.error}</p>}
      </div>
    </div>
  </dialog>;
}
