import { useCallback, useSyncExternalStore } from "react";

// Light/dark override. No stored value means "follow the system".
// The inline script in index.html applies the stored value before first paint.
export type ColorSchemePreference = "system" | "light" | "dark";
export type ResolvedScheme = "light" | "dark";

const STORAGE_KEY = "sm-color-scheme";
const CHANGE_EVENT = "sm-color-scheme-change";
const darkQuery = () => window.matchMedia("(prefers-color-scheme: dark)");

function readStored(): ColorSchemePreference {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

function applyToDocument(preference: ColorSchemePreference) {
  const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
  if (meta) meta.content = preference === "system" ? "light dark" : preference;
}

export function setColorScheme(preference: ColorSchemePreference) {
  try {
    if (preference === "system") localStorage.removeItem(STORAGE_KEY);
    else localStorage.setItem(STORAGE_KEY, preference);
  } catch {
    // Storage blocked: still apply it for this visit
  }
  applyToDocument(preference);
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

function subscribe(onChange: () => void) {
  const query = darkQuery();
  // Another tab changed the override
  const onStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY) {
      applyToDocument(readStored());
      onChange();
    }
  };
  query.addEventListener("change", onChange);
  window.addEventListener("storage", onStorage);
  window.addEventListener(CHANGE_EVENT, onChange);
  return () => {
    query.removeEventListener("change", onChange);
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(CHANGE_EVENT, onChange);
  };
}

const snapshot = () => `${readStored()}|${darkQuery().matches ? "dark" : "light"}`;

export function useColorScheme() {
  const value = useSyncExternalStore(subscribe, snapshot, () => "system|light");
  const [preference, system] = value.split("|") as [ColorSchemePreference, ResolvedScheme];
  const resolved: ResolvedScheme = preference === "system" ? system : preference;

  // Two-state toggle: pick the opposite of what is on screen. Landing back on the
  // system scheme clears the override instead of pinning it.
  const toggle = useCallback(() => {
    const target: ResolvedScheme = resolved === "dark" ? "light" : "dark";
    setColorScheme(target === system ? "system" : target);
  }, [resolved, system]);

  return { preference, resolved, system, setPreference: setColorScheme, toggle };
}
