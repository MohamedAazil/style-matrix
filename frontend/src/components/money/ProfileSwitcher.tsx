import { NativeSelect } from "@/components/ui/native-select";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { ApiError, errorMessage } from "@/lib/apiError";
import type { ProfilesResponse } from "@/lib/money/api";
import { useEffect, useState } from "react";

// Compact picker for the active style profile, for pages that show outfit ideas.
// Renders nothing until the user has at least one profile.
export default function ProfileSwitcher({ className = "", onChange }: { className?: string; onChange?: (activeId: number | null) => void }) {
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const [data, setData] = useState<ProfilesResponse | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!isReady) return;
    let isCurrent = true;
    apiJson<ProfilesResponse>("/money/profiles")
      .then((response) => {
        if (isCurrent) setData(response);
      })
      .catch(() => undefined);
    return () => {
      isCurrent = false;
    };
  }, [apiJson, isReady]);

  if (!data || data.profiles.length === 0) return null;

  const select = async (value: string) => {
    setBusy(true);
    try {
      const next = value
        ? await apiJson<ProfilesResponse>(`/money/profiles/${value}/activate`, "POST")
        : await apiJson<ProfilesResponse>("/money/profiles/deactivate", "POST");
      setData(next);
      onChange?.(next.active_id);
    } catch (error) {
      if (!(error instanceof ApiError && error.upgrade)) showToast(errorMessage(error), { isError: true });
    } finally {
      setBusy(false);
    }
  };

  return (
    <label className={`inline-flex items-center gap-2 text-sm ${className}`}>
      <span className="text-muted-foreground">Style</span>
      <NativeSelect value={data.active_id ?? ""} disabled={busy} onChange={(event) => select(event.target.value)} aria-label="Active style profile">
        <option value="">No profile</option>
        {data.profiles.map((profile) => (
          <option key={profile.id} value={profile.id}>{profile.name}{profile.locked ? " (Pro)" : ""}</option>
        ))}
      </NativeSelect>
    </label>
  );
}
