import { useApi } from "@/hooks/useApi";
import { useCallback } from "react";

// apiJson parses a body, which 204 responses don't have
export function useApiDelete() {
  const { apiFetch } = useApi();
  return useCallback(async (path: string) => {
    await apiFetch(path, { method: "DELETE" });
  }, [apiFetch]);
}

export function browserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function allTimezones(): string[] {
  try {
    return Intl.supportedValuesOf("timeZone");
  } catch {
    return [browserTimezone(), "UTC"];
  }
}

const GEOLOCATION_TIMEOUT_MS = 10000;

// About 1 km of precision is plenty for weather, and shares less about the user
export function currentCoords(): Promise<{ latitude: number; longitude: number }> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) {
      reject(new Error("Location isn't available in this browser"));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => resolve({
        latitude: Number(coords.latitude.toFixed(2)),
        longitude: Number(coords.longitude.toFixed(2)),
      }),
      reject,
      { timeout: GEOLOCATION_TIMEOUT_MS },
    );
  });
}
