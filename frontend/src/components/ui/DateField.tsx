import type { ComponentProps } from "react";
import { formatDate } from "../../format";

type Props = Omit<ComponentProps<"input">, "type" | "value"> & { value: string };

export function DateField({ value, ...props }: Props) {
  return <span className="date-field">
    <input type="date" value={value} {...props} />
    {value && <span className="date-field-value" aria-hidden="true">{formatDate(value)}</span>}
  </span>;
}
