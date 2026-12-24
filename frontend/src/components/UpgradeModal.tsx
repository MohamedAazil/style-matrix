import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage, UPGRADE_EVENT, type UpgradeDetail } from "@/lib/apiError";
import { startCheckout } from "@/lib/money/api";
import { Check, Crown, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

const METRIC_TITLES: Record<string, string> = {
  tryons: "You've used this month's try-ons",
  chat_messages: "You've reached today's chat limit",
  imports: "You've used this month's order imports",
  trips: "Plan more trips with Pro",
  style_profiles: "Add more style profiles with Pro",
};

const METRIC_UNITS: Record<string, string> = {
  tryons: "try-ons this month",
  chat_messages: "messages today",
  imports: "imports this month",
  trips: "trips",
  style_profiles: "style profiles",
};

const PRO_HIGHLIGHTS = [
  "Unlimited virtual try-ons",
  "Unlimited stylist chat and order imports",
  "Unlimited trips with packing lists",
  "Style profiles for work, weekend and more",
];

// Opens whenever an API call answers 402 (a plan limit). Mounted once in the Dashboard.
export default function UpgradeModal() {
  const [detail, setDetail] = useState<UpgradeDetail | null>(null);
  const [starting, setStarting] = useState(false);
  const navigate = useNavigate();
  const { apiJson } = useApi();
  const { showToast } = useToast();

  useEffect(() => {
    const open = (event: Event) => setDetail((event as CustomEvent<UpgradeDetail>).detail);
    window.addEventListener(UPGRADE_EVENT, open);
    return () => window.removeEventListener(UPGRADE_EVENT, open);
  }, []);

  const title = detail?.code === "limit_reached" && detail.metric
    ? METRIC_TITLES[detail.metric] ?? "You've reached your plan's limit"
    : "Unlock this with Pro";
  const hasUsage = typeof detail?.limit === "number" && typeof detail?.used === "number";
  const percent = hasUsage && detail!.limit! > 0 ? Math.min(100, Math.round((detail!.used! / detail!.limit!) * 100)) : 100;

  const upgrade = async () => {
    setStarting(true);
    try {
      await startCheckout(apiJson, navigate);
      setDetail(null);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't start the upgrade. Please try again."), { isError: true });
    } finally {
      setStarting(false);
    }
  };

  return (
    <Dialog open={detail !== null} onOpenChange={(isOpen) => !isOpen && setDetail(null)}>
      <DialogContent className="overflow-hidden p-0">
        <div className="bg-linear-to-br from-indigo-500/25 via-fuchsia-500/10 to-rose-500/20 px-6 pt-6 pb-5 border-b">
          <div className="mb-3 inline-flex size-10 items-center justify-center rounded-xl bg-linear-to-br from-indigo-500 to-rose-500 text-white shadow-lg">
            <Crown className="size-5" aria-hidden />
          </div>
          <DialogHeader className="mb-0">
            <DialogTitle>{title}</DialogTitle>
            <DialogDescription>{detail?.message}</DialogDescription>
          </DialogHeader>
          {hasUsage && (
            <div className="mt-4">
              <div className="flex justify-between text-xs text-muted-foreground mb-1.5">
                <span>{detail!.used} of {detail!.limit} {METRIC_UNITS[detail!.metric ?? ""] ?? "used"}</span>
                <span>Free plan</span>
              </div>
              <div
                role="progressbar"
                aria-label="Plan usage"
                aria-valuemin={0}
                aria-valuemax={detail!.limit}
                aria-valuenow={detail!.used}
                className="h-2 rounded-full bg-muted overflow-hidden"
              >
                <div className="h-full rounded-full bg-linear-to-r from-amber-400 to-rose-500" style={{ width: `${percent}%` }} />
              </div>
            </div>
          )}
        </div>
        <div className="px-6 pb-6 pt-5">
          <p className="text-sm font-semibold mb-3">
            Pro <span className="text-muted-foreground font-normal">· $7.99 a month, cancel any time</span>
          </p>
          <ul className="space-y-2">
            {PRO_HIGHLIGHTS.map((highlight) => (
              <li key={highlight} className="flex items-start gap-2 text-sm">
                <Check className="size-4 mt-0.5 text-success shrink-0" aria-hidden />
                {highlight}
              </li>
            ))}
          </ul>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDetail(null)}>Not now</Button>
            <Button
              variant="outline"
              onClick={() => {
                setDetail(null);
                navigate("/pricing");
              }}
            >
              See plans
            </Button>
            <Button onClick={upgrade} disabled={starting} className="bg-linear-to-r from-indigo-500 to-rose-500 text-white hover:opacity-90">
              {starting ? <Loader2 className="animate-spin" /> : <Crown />}
              Upgrade now
            </Button>
          </DialogFooter>
        </div>
      </DialogContent>
    </Dialog>
  );
}
