import { formatDate, numberFormatter } from "../../format";
import type { RatioInput } from "../../api/client";
import { copy } from "../../text";
import { formatValue } from "../../pages/company/financialData";

const ratioNumber = numberFormatter({ maximumFractionDigits: 2 });
const percent = numberFormatter({ style: "percent", maximumFractionDigits: 2 });

export function ratioProvenance(input: RatioInput): string[] {
  const value = input.unit.endsWith("/shares") ? ratioNumber.format(input.value) : formatValue(input.value);
  return [
    `${input.name ?? input.metric ?? input.tag ?? input.formula ?? input.source} · ${value} ${input.unit}`,
    [
      input.source,
      input.tag && [input.namespace, input.tag].filter(Boolean).join(":"),
      input.end && (input.start ? `${formatDate(input.start)} ${copy.toLowercase} ${formatDate(input.end)}` : formatDate(input.end)),
      input.filed && `${copy.availableFrom} ${formatDate(input.filed)}`,
      input.availability,
      ...(input.accessions ?? []),
      input.observed && `${copy.observedOn} ${formatDate(input.observed)}`,
      input.weight != null && `${copy.weight} ${percent.format(input.weight)}`,
      input.analysts != null ? `${input.analysts} ${copy.analysts.toLowerCase()}` :
        input.weight != null ? copy.analystCountUnavailable : null,
    ].filter(Boolean).join(" · "),
    ...(input.formula && input.name ? [input.formula] : []),
    ...(input.derivation ? [
      input.derivation.formula ?? copy.differenceBetweenReportedPeriods,
      ...(input.derivation.periods ?? []).map(([start, end], index) =>
        `${input.derivation?.tags?.[index] ?? ""} · ${[start, end].filter(Boolean).map(formatDate).join(` ${copy.toLowercase} `)}`),
    ] : []),
    ...(input.components ?? []).flatMap(ratioProvenance),
  ];
}
