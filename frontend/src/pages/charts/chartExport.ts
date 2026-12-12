import { copy } from "../../text";
import type { chartData } from "./chartData";
import { chartOptions, init, type ChartTheme } from "./chartOptions";

import { exportSettings, pngSize, type ExportSettings } from "./chartExportSettings";

export function activeChartTheme(): ChartTheme {
  return typeof document !== "undefined" && document.documentElement?.dataset?.theme === "dark" ? "dark" : "light";
}

export function exportSvg(
  data: ReturnType<typeof chartData>, title: string, tickers: string[], settings?: Partial<ExportSettings>, theme?: ChartTheme,
): string {
  const image = exportSettings(settings);
  const { width, height } = image;
  const resolvedTheme = theme ?? activeChartTheme();
  const instance = init(null, undefined, { renderer: "svg", ssr: true, width, height });
  try {
    instance.setOption(chartOptions(data, title || tickers.join(" · "), { image, width, theme: resolvedTheme }));
    return instance.renderToSVGString();
  } finally {
    instance.dispose();
  }
}

export async function exportPng(
  data: ReturnType<typeof chartData>, title: string, tickers: string[], settings?: Partial<ExportSettings>, theme?: ChartTheme,
): Promise<Blob> {
  const imageSettings = exportSettings(settings);
  const svg = exportSvg(data, title, tickers, imageSettings, theme);
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml;charset=utf-8" }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    const { width, height } = pngSize(imageSettings);
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error(copy.pngExportIsUnavailableHere);
    context.drawImage(image, 0, 0, width, height);
    return await new Promise((resolve, reject) => canvas.toBlob(
      blob => blob ? resolve(blob) : reject(new Error(copy.couldNotCreatePng)), "image/png",
    ));
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function download(blob: Blob, extension: "svg" | "png") {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `fundterm-chart.${extension}`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
