import type { chartData } from "./chartData";
import { chartOptions, init } from "./chartOptions";

const width = 1200;
const height = 600;

export function exportSvg(
  data: ReturnType<typeof chartData>, title: string, tickers: string[], created = new Date(),
): string {
  const instance = init(null, undefined, { renderer: "svg", ssr: true, width, height });
  try {
    instance.setOption(chartOptions(data, title, tickers, created, true));
    return instance.renderToSVGString();
  } finally {
    instance.dispose();
  }
}

export async function exportPng(
  data: ReturnType<typeof chartData>, title: string, tickers: string[], created = new Date(),
): Promise<Blob> {
  const svg = exportSvg(data, title, tickers, created);
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml;charset=utf-8" }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = width * 2;
    canvas.height = height * 2;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("PNG kann hier nicht erstellt werden.");
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve, reject) => canvas.toBlob(
      blob => blob ? resolve(blob) : reject(new Error("PNG konnte nicht erstellt werden.")), "image/png",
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
