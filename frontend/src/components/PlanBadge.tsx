import { Badge } from "@/components/ui/badge";
import { isFeatureEnabled, useFeatures } from "@/lib/features";
import { usePlan } from "@/lib/money/api";
import { Crown, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";

// The user's plan, shown in the sidebar and the More sheet. Links to the pricing page.
export default function PlanBadge({ className = "" }: { className?: string }) {
  const { data } = useFeatures();
  const { isPro, cancelAtPeriodEnd, loading } = usePlan();
  const billingOn = isFeatureEnabled(data, "billing");

  if (!billingOn) {
    return <Badge variant="outline" className={className}>Free plan</Badge>;
  }

  if (isPro) {
    return (
      <Link
        to="/pricing"
        className={`inline-flex rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${className}`}
        aria-label={cancelAtPeriodEnd ? "Pro plan, ends at the end of this period. Manage plan" : "Pro plan. Manage plan"}
      >
        <Badge variant="pro">
          <Crown />
          Pro{cancelAtPeriodEnd ? " · ending" : ""}
        </Badge>
      </Link>
    );
  }

  return (
    <Link
      to="/pricing"
      className={`group inline-flex items-center gap-1.5 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${className}`}
      aria-label="Free plan. Upgrade to Pro"
      aria-busy={loading || undefined}
    >
      <Badge variant="outline">Free plan</Badge>
      <span className="inline-flex items-center gap-0.5 text-[11px] font-semibold text-brand group-hover:text-brand-soft">
        <Sparkles className="size-3" />
        Upgrade
      </span>
    </Link>
  );
}
