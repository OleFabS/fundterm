import { useState } from "react";
import type { chartData } from "./chartData";
import { download, exportPng, exportSvg } from "./chartExport";

export function ChartActions({ data, title, tickers }: {
  data: ReturnType<typeof chartData>; title: string; tickers: string[];
}) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(format: "png" | "svg" | "clipboard") {
    setBusy(true);
    setMessage("");
    try {
      if (format === "svg") {
        download(new Blob([exportSvg(data, title, tickers)], { type: "image/svg+xml" }), "svg");
      } else if (format === "clipboard") {
        if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") {
          throw new Error("Dieser Browser unterstützt keine Bilder in der Zwischenablage.");
        }
        await navigator.clipboard.write([new ClipboardItem({
          "image/png": exportPng(data, title, tickers),
        })]);
        setMessage("Bild kopiert.");
      } else {
        download(await exportPng(data, title, tickers), "png");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Export fehlgeschlagen.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="builder-fields" aria-label="Export">
    <button className="control" disabled={busy} onClick={() => void run("png")}>PNG (2×)</button>
    <button className="control" disabled={busy} onClick={() => void run("svg")}>SVG</button>
    <button className="control" disabled={busy} onClick={() => void run("clipboard")}>Bild kopieren</button>
    {message && <small role="status">{message}</small>}
  </div>;
}
