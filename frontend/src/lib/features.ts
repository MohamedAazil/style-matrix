import { useEffect, useState } from "react";

// Matches FEATURES in backend/app/config.py
export type FeatureName =
  | "daily_push"
  | "calendar_sync"
  | "trips"
  | "chat_stylist"
  | "order_import"
  | "try_on"
  | "selfie_logging"
  | "shopping"
  | "resale"
  | "billing"
  | "polls"
  | "lookbook"
  | "stylists"
  | "taste_model"
  | "sustainability"
  | "b2b_api";

export type FeatureMode = "live" | "demo" | "not_configured";

export interface FeatureStatus {
  enabled: boolean;
  mode: FeatureMode;
  provider: string | null;
}

export interface FeaturesResponse {
  features: Record<FeatureName, FeatureStatus>;
  llm: { provider: string; configured: boolean };
  push: { vapid_public_key: string | null };
}

let cached: Promise<FeaturesResponse | null> | null = null;

// Public and cheap, fetched once per page load. Resolves to null if the backend can't be reached.
export function fetchFeatures(): Promise<FeaturesResponse | null> {
  if (!cached) {
    cached = fetch(`${import.meta.env.VITE_BACKEND_URL}/api/features`)
      .then((response) => (response.ok ? (response.json() as Promise<FeaturesResponse>) : null))
      .catch(() => null);
  }
  return cached;
}

// Unknown (still loading, or the backend is down) counts as enabled, so nothing flickers away
export function isFeatureEnabled(data: FeaturesResponse | null, name: FeatureName): boolean {
  return data?.features[name]?.enabled ?? true;
}

export function featureMode(data: FeaturesResponse | null, name: FeatureName): FeatureMode | null {
  return data?.features[name]?.mode ?? null;
}

export function useFeatures() {
  const [data, setData] = useState<FeaturesResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let isCurrent = true;
    fetchFeatures().then((response) => {
      if (!isCurrent) return;
      setData(response);
      setLoading(false);
    });
    return () => {
      isCurrent = false;
    };
  }, []);

  return { data, loading };
}
