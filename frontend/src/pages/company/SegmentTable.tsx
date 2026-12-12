import { formatDate } from "../../format";
import { copy } from "../../text";
import { LoadingStatus } from "../../components/ui/LoadingStatus";
import { revalidateInterval } from "../../components/ui/RevalidationBar";
import { ChartLink } from "../charts/ChartLink";
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type SegmentValue, type SegmentBlock } from "../../api/client";
import { FinancialCell } from "./FinancialCell";
import { periodLabel } from "./financialData";

type Cadence = "annual" | "quarter";

export function SegmentTables({ ticker, cik, renderBlocks }: {
  ticker: string; cik: string;
  renderBlocks?: (blocks: SegmentBlock[]) => ReactNode;
}) {
  const [cadence, setCadence] = useState<Cadence>("annual");
  const result = useQuery({
    queryKey: ["segments", ticker], queryFn: ({ signal }) => api.segments(ticker, signal),
    refetchInterval: revalidateInterval,
  });

  if (result.isPending) return <LoadingStatus label={copy.loadingSecSegments} />;
  if (result.isError) return <p role="alert">{copy.secSegments} {result.error.message}</p>;
  if (result.data.blocks.length === 0) return <p className="notice">{copy.noSecSegmentDataAvailable}</p>;

  const latest = result.data.blocks.flatMap(block => block.total.values)
    .reduce((end, value) => value.end > end ? value.end : end, "");
  return <section className="financials segment-tables" aria-label={copy.secSegmentsLabel}>
    {result.data.stale && !result.data.refreshing && <p className="notice" role="status">{copy.usingCachedSecSegmentData}</p>}
    {renderBlocks ? renderBlocks(result.data.blocks) : <>
    <div className="financial-toolbar">
      <div className="segmented" role="group" aria-label={copy.segmentPeriod}>
        <button type="button" className="control" aria-pressed={cadence === "annual"} onClick={() => setCadence("annual")}>{copy.annual}</button>
        <button type="button" className="control" aria-pressed={cadence === "quarter"} onClick={() => setCadence("quarter")}>{copy.quarterly}</button>
      </div>
    </div>
    {result.data.blocks.map(block => <SegmentTable
      key={JSON.stringify([block.tag, block.axis, block.fixed_axis, block.fixed_member, block.title])}
      block={block} cadence={cadence} cik={cik} latest={latest} ticker={ticker}
    />)}
    </>}
  </section>;
}

function SegmentTable({ block, cadence, cik, latest, ticker }: {
  block: SegmentBlock; cadence: Cadence; cik: string; latest: string; ticker: string;
}) {
  const allRows = block.total.values.length ? [...block.rows, block.total] : block.rows;
  const columns = new Map<string, SegmentValue>();
  const depths = new Map<string, number>();
  const memberLabels = new Map(block.rows.map(row => [row.member, row.label]));
  for (const row of block.rows) {
    if (row.member) depths.set(row.member, row.parent ? (depths.get(row.parent) ?? 0) + 1 : 0);
  }
  const rowUnits = allRows.flatMap(row => {
    const byUnit = new Map<string, Map<string, SegmentValue>>();
    for (const value of row.values) {
      if (value.period !== cadence && !(cadence === "annual" && value.period === "ltm" && value.end === latest)) continue;
      const key = value.period === "ltm" ? "LTM" : value.end;
      const cells = byUnit.get(value.unit) ?? new Map<string, SegmentValue>();
      const previous = cells.get(key);
      if (!previous || (previous.derived && !value.derived) ||
        (previous.derived === value.derived && (previous.filed ?? "") < (value.filed ?? ""))) {
        cells.set(key, value);
      }
      byUnit.set(value.unit, cells);
      if (row !== block.total) columns.set(key, value);
    }
    const units = byUnit.size ? [...byUnit.entries()] : [["", new Map<string, SegmentValue>()] as const];
    return units.map(([unit, cells]) => ({ row, unit, cells }));
  });
  const ordered = [...columns.entries()].sort(([a], [b]) => b.localeCompare(a));
  return <section className="segment-block" aria-label={block.title}>
    <h2>{block.title}</h2>
    {block.warning && <p className="notice">{block.warning}</p>}
    {ordered.length === 0 ? <p className="notice">{copy.noValuesAvailableForThisPeriod}</p> :
      <div className="table-scroll" tabIndex={0} aria-label={block.title}>
        <table>
          <thead><tr><th scope="col">{copy.metric}</th>{ordered.map(([key, column]) =>
            <th key={key} scope="col">{periodLabel(column, cadence)}<small>{formatDate(column.end)}</small></th>,
          )}</tr></thead>
          <tbody>{rowUnits.map(({ row, unit, cells }) => <tr key={JSON.stringify([row.member, unit])}>
            <th scope="row" style={row.parent ? {
              paddingInlineStart: 14 + 18 * (depths.get(row.member ?? "") ?? 1),
            } : undefined}>{row.label} <small>{unit}</small>
              <ChartLink ticker={ticker} cadence={cadence} id={JSON.stringify([
                "segment", block.title, row.label, unit, row === block.total ? "total" : "row",
              ])} />
            </th>
            {ordered.map(([key]) => {
              const value = cells.get(key);
                    const parent = value?.parent === undefined ? row.parent : value.parent;
              const detail = value && <>
                {value.axis && <div>{copy.axis} {value.axis}</div>}
                {value.member && <div>{copy.member} {value.member}</div>}
                      {parent && <div>{copy.childOf} {memberLabels.get(parent) ?? parent}</div>}
                {value.fixed_member && <div>{value.fixed_axis}: {value.fixed_member}</div>}
                {value.accessions.filter(Boolean).map(accession =>
                  <div key={accession}><a target="_blank" rel="noreferrer" href={
                    `https://www.sec.gov/Archives/edgar/data/${Number(cik)}/${accession.replaceAll("-", "")}/${accession}-index.html`
                  }>{copy.secFiling} {accession}</a></div>,
                )}
              </>;
              return <td key={key}><FinancialCell value={value && { ...value, tag: value.tag.split(":").at(-1) ?? value.tag }} detail={detail} /></td>;
            })}
          </tr>)}</tbody>
        </table>
      </div>}
  </section>;
}
