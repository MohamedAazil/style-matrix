import { Button } from "@/components/ui/button";
import { useToast } from "@/context/ToastContext";
import { getCategoryName } from "@/lib/categories";
import { cn } from "@/lib/utils";
import type { LucideIcon } from "lucide-react";
import { Check, Copy } from "lucide-react";
import { useState, type ReactNode } from "react";

export function StatTile({ icon: Icon, label, value, detail, accent = "indigo" }: {
  icon: LucideIcon;
  label: string;
  value: ReactNode;
  detail?: ReactNode;
  accent?: "indigo" | "emerald" | "rose" | "amber" | "sky";
}) {
  const accents = {
    indigo: "bg-indigo-500/15 text-brand",
    emerald: "bg-emerald-500/15 text-success",
    rose: "bg-rose-500/15 text-highlight",
    amber: "bg-amber-500/15 text-warning",
    sky: "bg-sky-500/15 text-info",
  };
  return (
    <div className="rounded-2xl border bg-card p-4 flex flex-col gap-2 min-w-0">
      <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
        <span className={cn("grid size-7 place-items-center rounded-lg", accents[accent])}>
          <Icon className="size-4" aria-hidden="true" />
        </span>
        <span className="truncate">{label}</span>
      </div>
      <div className="text-2xl font-bold tracking-tight tabular-nums truncate">{value}</div>
      {detail && <div className="text-xs text-muted-foreground">{detail}</div>}
    </div>
  );
}

export function Section({ title, description, action, children, className }: {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("rounded-2xl border bg-card p-4 md:p-5", className)} aria-label={title}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-base font-semibold">{title}</h3>
          {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function CopyButton({ value, label = "Copy", className, size = "sm", variant = "outline" }: {
  value: string;
  label?: string;
  className?: string;
  size?: "sm" | "xs" | "default" | "icon-sm";
  variant?: "outline" | "secondary" | "ghost" | "default";
}) {
  const { showToast } = useToast();
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      showToast("Couldn't copy. Select the text and copy it manually.", { isError: true });
    }
  };
  const Icon = copied ? Check : Copy;
  return (
    <Button type="button" variant={variant} size={size} onClick={copy} className={className} aria-label={size === "icon-sm" ? label : undefined}>
      <Icon />
      {size !== "icon-sm" && (copied ? "Copied" : label)}
    </Button>
  );
}

export function ItemThumb({ url, name, category, detail, className }: {
  url: string;
  name?: string | null;
  category?: string;
  detail?: ReactNode;
  className?: string;
}) {
  const title = name || (category !== undefined ? getCategoryName(category) : "Item");
  return (
    <figure className={cn("min-w-0", className)}>
      <div className="aspect-square overflow-hidden rounded-xl bg-tile">
        <img src={url} alt={title} loading="lazy" className="size-full object-contain" />
      </div>
      <figcaption className="mt-1.5 min-w-0">
        <p className="truncate text-sm">{title}</p>
        {detail && <p className="truncate text-xs text-muted-foreground">{detail}</p>}
      </figcaption>
    </figure>
  );
}

export function SkeletonBlocks({ count = 4, className }: { count?: number; className?: string }) {
  return (
    <div aria-busy="true" aria-label="Loading" className={cn("grid grid-cols-2 lg:grid-cols-4 gap-4", className)}>
      {Array.from({ length: count }, (_, index) => (
        <div key={index} className="h-28 rounded-2xl border skeleton" />
      ))}
    </div>
  );
}
