import { useApi } from "@/hooks/useApi";
import { useEffect, useSyncExternalStore } from "react";

// --- Shared ------------------------------------------------------------------

export type ProviderMode = "live" | "demo" | "not_configured";
export type Slot = "top" | "bottom" | "full" | "outer" | "shoes" | "accessory";
export type ApiJson = <T>(path: string, method?: string, body?: unknown) => Promise<T>;

export const formatMoney = (amount: number | null | undefined, currency = "USD") =>
  new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    maximumFractionDigits: amount != null && Number.isInteger(amount) ? 0 : 2,
  }).format(amount ?? 0);

export const formatCents = (cents: number | null | undefined, currency = "USD") =>
  formatMoney((cents ?? 0) / 100, currency);

// --- Shop the gaps -------------------------------------------------------------

export interface PieceThumb {
  id: number;
  url: string | null;
  category: string;
}

export interface GapProduct {
  id: string;
  name: string;
  brand: string;
  price: number;
  currency: string;
  category: number;
  color: string;
  merchant: string;
  image_url: string;
  product_url: string;
  slot: Slot | null;
  new_outfits: number;
  goes_with: number;
  match: number;
  similar_item: { id: number; name: string | null; url: string | null } | null;
  pairs_with: PieceThumb[];
  score: number;
  headline: string;
}

export interface GapsResponse {
  mode: ProviderMode;
  summary: { current_outfits: number; slots: Record<Slot, number>; missing_slots: Slot[] };
  products: GapProduct[];
}

export interface ClicksResponse {
  total_clicks: number;
  estimated_commission: number;
  commission_rate: number;
  by_merchant: { merchant: string | null; clicks: number; click_value: number; estimated_commission: number }[];
  recent: { product_id: string; name: string; merchant: string | null; price: number | null; placement: string | null; created_at: string }[];
}

// --- Resell -------------------------------------------------------------------

export type Platform = "ebay" | "vinted" | "depop";
export type ListingStatus = "draft" | "listed" | "sold" | "withdrawn";

export const PLATFORMS: { id: Platform; name: string; hint: string }[] = [
  { id: "ebay", name: "eBay", hint: "Biggest audience, auctions or fixed price" },
  { id: "vinted", name: "Vinted", hint: "No seller fees, everyday fashion" },
  { id: "depop", name: "Depop", hint: "Vintage and streetwear crowd" },
];

export interface ResaleItem {
  id: number;
  url: string | null;
  category: string;
  name: string | null;
  brand: string | null;
  color: string | null;
  price: number | null;
  resale_status: string | null;
}

export interface Listing {
  id: number;
  item_id: number;
  platform: Platform;
  platform_name: string;
  title: string;
  description: string | null;
  suggested_price: number | null;
  price: number | null;
  currency: string;
  status: ListingStatus;
  external_id: string | null;
  external_url: string | null;
  created_at: string | null;
  updated_at: string | null;
  sold_at: string | null;
  item: ResaleItem | null;
  generated_by?: string;
  mode?: ProviderMode;
}

export interface PriceSuggestion {
  price: number;
  retail: number;
  retail_known: boolean;
  retention: number;
  age_months: number;
  age_factor: number;
}

export interface ResaleCandidate {
  item: ResaleItem;
  reason: "never_worn" | "idle" | "in_rotation";
  wear_count: number;
  last_worn_at: string | null;
  idle_days: number | null;
  suggested: PriceSuggestion;
  listings: Listing[];
}

export interface CandidatesResponse {
  mode: ProviderMode;
  idle_days: number;
  potential_value: number;
  candidates: ResaleCandidate[];
}

export interface ListingsResponse {
  mode: ProviderMode;
  stats: { drafts: number; listed: number; sold: number; earned: number; asking: number };
  listings: Listing[];
}

// --- Plans and billing ---------------------------------------------------------

export type PlanId = "free" | "pro";

export interface PlanInfo {
  id: PlanId;
  name: string;
  price_cents: number;
  currency: string;
  interval: string;
  limits: Record<string, number | null>;
  highlights: string[];
}

export interface Meter {
  metric: string;
  label: string;
  period: "month" | "day" | "total";
  period_label: string;
  used: number;
  limit: number | null;
}

export interface SubscriptionInfo {
  plan: PlanId;
  status: string;
  provider: string | null;
  current_period_end: string | null;
  cancel_at_period_end: boolean;
  has_portal: boolean;
}

export interface BillingOverview {
  plan: PlanId;
  mode: ProviderMode;
  subscription: SubscriptionInfo | null;
  plans: PlanInfo[];
  meters: Meter[];
}

export interface CheckoutSessionView {
  session_id: string;
  plan: PlanId;
  plan_name: string;
  price_cents: number | null;
  currency: string;
  interval: string | null;
  status: "open" | "completed" | "expired";
  highlights: string[];
  mode: ProviderMode;
}

export interface StyleProfile {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
  locked: boolean;
  created_at: string | null;
}

export interface ProfilesResponse {
  plan: PlanId;
  limit: number | null;
  profiles: StyleProfile[];
  active_id: number | null;
  presets: { name: string; description: string }[];
}

export interface PlanResponse {
  plan: PlanId;
  mode: ProviderMode;
  cancel_at_period_end: boolean;
}

// --- Plan store ----------------------------------------------------------------

// Fired after anything changes the user's plan, so every badge refreshes
export const PLAN_CHANGED_EVENT = "sm:plan-changed";

export function notifyPlanChanged() {
  window.dispatchEvent(new Event(PLAN_CHANGED_EVENT));
}

interface PlanState {
  plan: PlanResponse | null;
  loading: boolean;
  failed: boolean;
}

let planState: PlanState = { plan: null, loading: true, failed: false };
let inflight: Promise<void> | null = null;
let loaded = false;
const listeners = new Set<() => void>();

// Forget the cached plan, e.g. on sign-out, so the next account never sees the last one's badge
let generation = 0;

export function resetPlan() {
  generation += 1;
  inflight = null;
  loaded = false;
  setPlanState({ plan: null, loading: true, failed: false });
}

function setPlanState(next: PlanState) {
  planState = next;
  listeners.forEach((listener) => listener());
}

function loadPlan(apiJson: ApiJson, force = false): Promise<void> {
  if (inflight) return inflight;
  if (loaded && !force) return Promise.resolve();
  const started = generation;
  // A reply that arrives after a sign-out belongs to the previous account: drop it
  const request: Promise<void> = apiJson<PlanResponse>("/money/plan")
    .then((plan) => {
      if (started === generation) setPlanState({ plan, loading: false, failed: false });
    })
    .catch(() => {
      if (started === generation) setPlanState({ plan: planState.plan, loading: false, failed: true });
    })
    .finally(() => {
      if (started !== generation) return;
      loaded = true;
      if (inflight === request) inflight = null;
    });
  inflight = request;
  return inflight;
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};
const getSnapshot = () => planState;

// The signed-in user's plan, fetched once and shared by every caller
export function usePlan() {
  const { apiJson, isReady } = useApi();
  const state = useSyncExternalStore(subscribe, getSnapshot);

  useEffect(() => {
    if (!isReady) return;
    loadPlan(apiJson);
    const refresh = () => loadPlan(apiJson, true);
    window.addEventListener(PLAN_CHANGED_EVENT, refresh);
    return () => window.removeEventListener(PLAN_CHANGED_EVENT, refresh);
  }, [apiJson, isReady]);

  return {
    plan: state.plan?.plan ?? "free",
    isPro: state.plan?.plan === "pro",
    mode: state.plan?.mode ?? null,
    cancelAtPeriodEnd: state.plan?.cancel_at_period_end ?? false,
    loading: state.loading,
    failed: state.failed,
  };
}

// --- Checkout ------------------------------------------------------------------

// Starts the Pro checkout. Demo checkouts stay in the app; a hosted page is opened in place.
export async function startCheckout(apiJson: ApiJson, navigate: (path: string) => void) {
  const { url } = await apiJson<{ session_id: string; url: string }>("/money/billing/checkout", "POST", { plan: "pro" });
  openReturnedUrl(url, navigate);
}

// Follows a URL the backend returned: in-app routes are navigated, others loaded
export function openReturnedUrl(url: string, navigate: (path: string) => void) {
  try {
    const parsed = new URL(url, window.location.origin);
    const inApp = parsed.origin === window.location.origin
      || parsed.pathname.startsWith("/billing/demo-checkout")
      || (parsed.pathname === "/pricing" && parsed.searchParams.has("portal"));
    if (inApp) {
      navigate(`${parsed.pathname}${parsed.search}`);
      return;
    }
  } catch {
    // Not a URL we can parse; let the browser try
  }
  window.location.assign(url);
}
