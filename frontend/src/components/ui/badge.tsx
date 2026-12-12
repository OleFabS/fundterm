import type { ComponentProps } from "react";
import { cn } from "./button";

export type BadgeVariant = "default" | "secondary" | "outline" | "success" | "destructive";

const badgeVariants: Record<BadgeVariant, string> = {
  default: "border-transparent bg-primary/15 text-primary",
  secondary: "border-transparent bg-secondary text-secondary-foreground",
  outline: "border-border bg-transparent text-muted-foreground",
  success: "border-emerald-500/25 bg-emerald-500/10 text-emerald-500",
  destructive: "border-rose-500/25 bg-rose-500/10 text-rose-500",
};

export function Badge({
  className,
  variant = "secondary",
  ...props
}: ComponentProps<"span"> & { variant?: BadgeVariant }) {
  return (
    <span
      data-slot="badge"
      className={cn(
        "inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium tracking-tight transition-colors",
        badgeVariants[variant],
        className,
      )}
      {...props}
    />
  );
}
