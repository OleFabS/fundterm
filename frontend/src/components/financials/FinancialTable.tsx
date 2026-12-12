import { formatDate, numberFormatter } from "../../format";
import { copy } from "../../text";
import { Fragment, useState, type CSSProperties } from "react";
import type { ChartSeries } from "../../api/client";
import type { EvidenceTarget } from "../kpi/SourceViewer";
import { ratioProvenance } from "./ratioProvenance";
import { STATUS_LABEL } from "../../pages/company/kpiData";
import { currencyOf, financialDecimals, financialUnit, isTotal, periodPoints, type Filters, type TablePeriod } from "./workspaceData";

export type TableRow = { series: ChartSeries; parent?: string };
export type ExpansionState = { all: boolean; exceptions: Set<string> };
type Cell = ReturnType<typeof periodPoints>[number];
type Source = (name: string, period: string, document?: string) => void;
export type TableProps = {
  columns: TablePeriod[]; filters: Filters; selected: string[]; colors: Map<string, string>; toggle: (id: string) => void;
  cik: string; openSource?: Source; openEvidence?: (target: EvidenceTarget) => void;
};

export function financialNumber(value: number, decimals: number, unit: string) {
  return `${numberFormatter({ minimumFractionDigits: decimals, maximumFractionDigits: decimals }).format(value)}${unit === "%" ? "%" : ""}`;
}

function CellValue({ cell, name, decimals, formula, cik, openSource, openEvidence, scaleDivisor = 1 }: {
  cell: Cell; name: string; decimals: number; formula?: string; cik: string; openSource?: Source;
  openEvidence?: (target: EvidenceTarget) => void; scaleDivisor?: number;
}) {
  const info = cell.provenance;
  const point = cell.point;
  const display = cell.value == null ? "–" : financialNumber(cell.value, decimals, cell.unit);
  const marker = `${info?.derived ? " †" : ""}${info?.confirmed === false ? " ?" : ""}`;
  const basis = point?.basis_end && (point.basis_start ? `${formatDate(point.basis_start)} ${copy.toLowercase} ${formatDate(point.basis_end)}` : formatDate(point.basis_end));
  if (cell.value == null) {
    const reason = info?.reason ?? point?.reason ?? copy.noValueAvailable;
    const detail = [reason, point?.convention, formula, ...(point?.inputs ?? []).flatMap(ratioProvenance)]
      .filter(Boolean).join("\n");
    return <span className="missing" aria-label={reason} title={detail}>{display}</span>;
  }
  if (!info) return <span>{display}</span>;
  const rangeDetail = point?.estimate && point.estimate_low != null && point.estimate_high != null
    ? `${copy.estimateRange} ${financialNumber(point.estimate_low / scaleDivisor, decimals, cell.unit)} – ${financialNumber(point.estimate_high / scaleDivisor, decimals, cell.unit)}`
    : undefined;
  const facts = [
    point?.estimate && copy.analystEstimate,
    point?.estimate && point.analysts != null && copy.analystsCount(point.analysts),
    rangeDetail,
    info.source, [point?.namespace, point?.tag].filter(Boolean).join(":"), point?.axis, point?.member,
    [point?.fixed_axis, point?.fixed_member].filter(Boolean).join(": "),
    info.derived && copy.derived, point?.status ? STATUS_LABEL[point.status] ?? point.status : info.confirmed === false && copy.unconfirmed,
    info.reason, basis && `${copy.periodBasis} ${basis}`,
    point?.observed && formatDate(point.observed),
    point?.estimated_end && copy.periodEndEstimated, point?.derivation?.formula, point?.convention, formula,
    ...(point?.inputs ?? []).flatMap(ratioProvenance),
  ].filter(Boolean).join("\n");
  return <details className="provenance">
    <summary className={info.confirmed === false ? "unconfirmed-financial" : point?.estimate ? "financial-estimate-value" : undefined} title={facts}>{display}{marker}</summary>
    <div className="source-detail">
      {facts}
      {info.accessions.filter(Boolean).map(accession => <div key={accession}>
        {cik ? <a target="_blank" rel="noreferrer" href={
          `https://www.sec.gov/Archives/edgar/data/${Number(cik)}/${accession.replaceAll("-", "")}/${accession}-index.html`
        }>{copy.secFiling} {accession}</a> : accession}
        {openEvidence && <>{" "}<button className="control" type="button"
          onClick={() => openEvidence({
            accession,
            label: name,
            period: point?.reported_period ?? point?.end ?? "",
            tag: [point?.namespace, point?.tag].filter(Boolean).join(":") || undefined,
            value: point?.value ?? undefined,
            quote: point?.quote,
          })}>{copy.inspectInFiling}</button></>}
      </div>)}
      {point?.quote && openSource && <button className="control" type="button"
        onClick={() => openSource(name, point.reported_period ?? point.end, point.document)}>{copy.openSource}</button>}
    </div>
  </details>;
}

export function FinancialTable({
  title,
  rows,
  columns,
  filters,
  selected,
  colors,
  toggle,
  cik,
  openSource,
  openEvidence,
  reorder,
  statement = false,
  expansion: controlledExpansion,
  onExpansionChange,
  hideActions = false,
}: TableProps & {
  title: string;
  rows: TableRow[];
  statement?: boolean;
  reorder?: (from: string, to: string) => void;
  expansion?: ExpansionState;
  onExpansionChange?: (next: ExpansionState) => void;
  hideActions?: boolean;
}) {
  const [internalExpansion, setInternalExpansion] = useState<ExpansionState>({
    all: statement,
    exceptions: new Set<string>(),
  });
  const expansion = controlledExpansion ?? internalExpansion;
  const setExpansion = (updater: ExpansionState | ((current: ExpansionState) => ExpansionState)) => {
    const next = typeof updater === "function" ? updater(expansion) : updater;
    if (onExpansionChange) onExpansionChange(next);
    else setInternalExpansion(next);
  };
  const parents = new Map(rows.map(row => [row.series.id, row.parent]));
  const expandable = new Set(rows.flatMap(row => row.parent && parents.has(row.parent) ? [row.parent] : []));
  const isExpanded = (id: string) => expansion.all !== expansion.exceptions.has(id);
  const allExpanded = [...expandable].every(isExpanded);
  const unitLabel = (series: ChartSeries) => {
    const { unit, scale } = financialUnit(series, filters);
    return [scale, unit].filter(Boolean).join(" ");
  };
  const commonSeries = rows.find(({ series }) => currencyOf(series.unit) === series.unit)?.series;
  const headerUnit = commonSeries ? unitLabel(commonSeries) : "";
  function toggleRow(id: string) {
    setExpansion(current => {
      const exceptions = new Set(current.exceptions);
      if (exceptions.has(id)) exceptions.delete(id);
      else exceptions.add(id);
      return { ...current, exceptions };
    });
  }
  function rowDepth(id: string) {
    const seen = new Set<string>();
    for (let parent = parents.get(id); parent && parents.has(parent) && !seen.has(parent); parent = parents.get(parent)) {
      if (!isExpanded(parent)) return null;
      seen.add(parent);
    }
    return seen.size;
  }
  return <>
    {statement && !hideActions && expandable.size > 0 && <div className="financial-table-actions">
      <button type="button" className="control"
        onClick={() => setExpansion({ all: !allExpanded, exceptions: new Set() })}>
        {allExpanded ? copy.collapseAll : copy.expandAll}
      </button>
    </div>}
    <div className="table-scroll financial-grid" tabIndex={0} aria-label={title}>
      <table>
        <thead><tr><th scope="col">{title}{headerUnit && <small className="financial-header-unit"> · {headerUnit}</small>}</th>{columns.map(column =>
          <th key={column.id} scope="col" className={column.estimate ? "financial-estimate-col" : undefined} title={formatDate(column.end)}>{column.label}</th>,
        )}</tr></thead>
        <tbody>{rows.map(({ series }) => {
          const depth = rowDepth(series.id);
          if (depth == null) return null;
          const cells = periodPoints(series, columns, filters);
          const unit = unitLabel(series);
          return <Fragment key={series.id}>
            <tr className={isTotal(series) ? "financial-total" : undefined}
              onDragOver={reorder ? event => event.preventDefault() : undefined}
              onDrop={reorder ? event => {
                event.preventDefault();
                reorder(event.dataTransfer.getData("text/plain"), series.id);
              } : undefined}>
              <th scope="row" style={{ "--row-depth": depth } as CSSProperties}>
                <div className="financial-row-heading">
                  <span className="financial-row-action">
                    {expandable.has(series.id) && <button type="button" className="control financial-expand"
                      aria-expanded={isExpanded(series.id)} aria-label={copy.subitemsOf(series.name)}
                      title={isExpanded(series.id) ? copy.collapseSubitems : copy.expandSubitems}
                      onClick={() => toggleRow(series.id)}>
                      <span aria-hidden="true" />
                    </button>}
                    {reorder && <button type="button" className="control chart-row-grip" draggable
                      aria-label={copy.moveRow(series.name)}
                      onDragStart={event => {
                        event.dataTransfer.setData("text/plain", series.id);
                        event.dataTransfer.effectAllowed = "move";
                      }}
                      onKeyDown={event => {
                        if (!["ArrowUp", "ArrowDown"].includes(event.key)) return;
                        event.preventDefault();
                        const index = rows.findIndex(row => row.series.id === series.id);
                        const target = rows[index + (event.key === "ArrowUp" ? -1 : 1)];
                        if (target) reorder(series.id, target.series.id);
                      }}>⠿</button>}
                  </span>
                  <label className="financial-row-label">
                    <input type="checkbox" checked={selected.includes(series.id)} style={{ accentColor: colors.get(series.id) }} onChange={() => toggle(series.id)} aria-label={series.name} />
                    <span><span className="financial-row-name">{series.name}</span>
                      {unit && unit !== headerUnit && <> <small>{unit}</small></>}
                    </span>
                  </label>
                </div>
              </th>
              {cells.map((cell, index) => <td key={columns[index].id} className={columns[index].estimate ? "financial-estimate-cell" : undefined}>
                <CellValue cell={cell} name={series.name} decimals={cell.decimals} cik={cik} openSource={openSource} openEvidence={openEvidence} formula={series.formula} scaleDivisor={cell.scale ? Number(filters.scale) : 1} />
              </td>)}
            </tr>
            {filters.growth && <tr className="financial-growth">
              <th scope="row" style={{ "--row-depth": depth } as CSSProperties}>{series.name} · {copy.percentChange}</th>
              {cells.map((cell, index) => <td key={columns[index].id} className={columns[index].estimate ? "financial-estimate-cell" : undefined}>
                <CellValue cell={{ ...cell, unit: "%", value: cell.growth?.value ?? null, provenance: cell.growth }}
                  name={series.name} decimals={financialDecimals("%", filters.decimals)} cik={cik} />
              </td>)}
            </tr>}
          </Fragment>;
        })}</tbody>
      </table>
    </div>
  </>;
}

export function downloadTable(ticker: string, rows: ChartSeries[], columns: TablePeriod[], filters: Filters) {
  const records = rows.flatMap(row => {
    const cells = periodPoints(row, columns, filters);
    return [
      [row.name, [cells[0]?.scale, cells[0]?.unit ?? row.unit].filter(Boolean).join(" "), ...cells.map(cell => cell.value ?? "")],
      ...(filters.growth ? [[`${row.name} · ${copy.percentChange}`, "%", ...cells.map(cell => cell.growth?.value ?? "")]] : []),
    ];
  });
  const escape = (field: string | number) => {
    const safe = typeof field === "string" && /^[\s]*[=+@-]/.test(field) ? `'${field}` : field;
    return `"${String(safe).replaceAll('"', '""')}"`;
  };
  const csv = [[copy.metric, copy.unit, ...columns.map(column => column.label)], ...records]
    .map(record => record.map(escape).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${ticker}-financials.csv`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
