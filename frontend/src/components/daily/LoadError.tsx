import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/page-states";
import { errorMessage } from "@/lib/apiError";
import type { LucideIcon } from "lucide-react";
import { RefreshCw } from "lucide-react";

export function LoadError({ icon, title, error, onRetry }: {
  icon: LucideIcon;
  title: string;
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <EmptyState icon={icon} title={title} description={errorMessage(error, "Please check your connection and try again.")}>
      <Button variant="secondary" onClick={onRetry}><RefreshCw /> Try again</Button>
    </EmptyState>
  );
}

export function CardSkeleton({ rows = 3, className = "h-28" }: { rows?: number; className?: string }) {
  return (
    <div aria-busy="true" aria-label="Loading" className="space-y-3">
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className={`${className} rounded-2xl border skeleton`} />
      ))}
    </div>
  );
}
