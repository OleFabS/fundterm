import { copy } from "../../text";
export const minDimension = 200;
export const maxDimension = 2400;

export type ExportSettings = {
  width: number;
  height: number;
  resolution: 1 | 2 | 3;
  showTitle: boolean;
  showLegend: boolean;
  labelSize: number;
  labelColor: string;
};

export const defaultExportSettings: ExportSettings = {
  width: 1200, height: 675, resolution: 2, showTitle: true, showLegend: true, labelSize: 11, labelColor: "",
};

export function exportSettings(settings: Partial<ExportSettings> = {}) {
  const resolved = { ...defaultExportSettings, ...settings };
  if (![resolved.width, resolved.height].every(size =>
    Number.isInteger(size) && size >= minDimension && size <= maxDimension,
  )) throw new Error(copy.exportDimensions(minDimension, maxDimension));
  return resolved;
}

export function pngSize(settings: ExportSettings) {
  return { width: settings.width * settings.resolution, height: settings.height * settings.resolution };
}
