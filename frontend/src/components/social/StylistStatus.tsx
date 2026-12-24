import { Badge } from "@/components/ui/badge";
import type { StylistRequestStatus } from "@/lib/social/types";

const STATUS: Record<StylistRequestStatus, { label: string; variant: "default" | "secondary" | "outline" | "success" | "warning" | "destructive" }> = {
  pending_payment: { label: "Awaiting payment", variant: "warning" },
  paid: { label: "Paid, waiting for stylist", variant: "default" },
  in_review: { label: "In review", variant: "default" },
  completed: { label: "Completed", variant: "success" },
  canceled: { label: "Canceled", variant: "outline" },
};

export function StylistStatusBadge({ status }: { status: StylistRequestStatus }) {
  const { label, variant } = STATUS[status] ?? { label: status, variant: "outline" as const };
  return <Badge variant={variant}>{label}</Badge>;
}

export function StylistAvatar({ name, url, size = "size-14" }: { name: string; url: string | null; size?: string }) {
  const initials = name.split(/\s+/).map((part) => part[0]).join("").slice(0, 2).toUpperCase();
  return url ? (
    <img loading="lazy" decoding="async" src={url} alt="" className={`${size} shrink-0 rounded-full object-cover bg-muted`} />
  ) : (
    <span aria-hidden className={`${size} shrink-0 grid place-items-center rounded-full bg-indigo-500/20 font-semibold text-brand-soft`}>
      {initials}
    </span>
  );
}
