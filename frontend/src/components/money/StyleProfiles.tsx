import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { ApiError, errorMessage } from "@/lib/apiError";
import { PLAN_CHANGED_EVENT, type ProfilesResponse, type StyleProfile } from "@/lib/money/api";
import { Check, Crown, Loader2, Lock, Pencil, Plus, Trash2, UserRoundCog } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

interface Draft {
  id: number | null;
  name: string;
  description: string;
}

function ProfileForm({ draft, busy, onChange, onSubmit, onCancel }: {
  draft: Draft;
  busy: boolean;
  onChange: (draft: Draft) => void;
  onSubmit: () => void;
  onCancel: () => void;
}) {
  const prefix = draft.id ? `profile-${draft.id}` : "profile-new";
  return (
    <form
      className="space-y-3 rounded-xl border bg-muted/20 p-3"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <div className="space-y-1.5">
        <Label htmlFor={`${prefix}-name`}>Name</Label>
        <Input id={`${prefix}-name`} value={draft.name} maxLength={40} placeholder="Work" autoFocus
          onChange={(event) => onChange({ ...draft, name: event.target.value })} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={`${prefix}-description`}>Style words</Label>
        <Textarea id={`${prefix}-description`} rows={2} maxLength={300} value={draft.description}
          placeholder="smart business casual, tailored, muted colours"
          onChange={(event) => onChange({ ...draft, description: event.target.value })} />
        <p className="text-[11px] text-muted-foreground">These words steer outfit ideas while the profile is on.</p>
      </div>
      <div className="flex justify-end gap-2">
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button type="submit" size="sm" disabled={busy || !draft.name.trim()}>
          {busy && <Loader2 className="animate-spin" />}
          {draft.id ? "Save" : "Add profile"}
        </Button>
      </div>
    </form>
  );
}

// Named style contexts (Work, Weekend...) that bias outfit suggestions
export default function StyleProfiles() {
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const [data, setData] = useState<ProfilesResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState<number | "form" | null>(null);

  const load = useCallback(() => {
    apiJson<ProfilesResponse>("/money/profiles")
      .then((response) => {
        setData(response);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, [apiJson]);

  useEffect(() => {
    if (!isReady) return;
    load();
    window.addEventListener(PLAN_CHANGED_EVENT, load);
    return () => window.removeEventListener(PLAN_CHANGED_EVENT, load);
  }, [isReady, load]);

  const run = async (key: number | "form", request: () => Promise<ProfilesResponse>, success?: string) => {
    setBusy(key);
    try {
      setData(await request());
      if (success) showToast(success);
      return true;
    } catch (error) {
      // 402s open the upgrade prompt on their own
      if (!(error instanceof ApiError && error.upgrade)) {
        showToast(errorMessage(error), { isError: true });
      }
      return false;
    } finally {
      setBusy(null);
    }
  };

  const save = async () => {
    if (!draft) return;
    const body = { name: draft.name.trim(), description: draft.description.trim() };
    const ok = await run("form", () => draft.id
      ? apiJson<ProfilesResponse>(`/money/profiles/${draft.id}`, "PATCH", body)
      : apiJson<ProfilesResponse>("/money/profiles", "POST", { ...body, activate: true }),
    draft.id ? "Profile saved" : `${body.name} is on. Outfit ideas will lean that way.`);
    if (ok) setDraft(null);
  };

  const toggle = (profile: StyleProfile) => {
    // Flip it straight away; the server's answer replaces this
    const previous = data;
    setData((current) => current && {
      ...current,
      active_id: profile.is_active ? null : profile.id,
      profiles: current.profiles.map((row) => ({ ...row, is_active: !profile.is_active && row.id === profile.id })),
    });
    run(profile.id, () => profile.is_active
      ? apiJson<ProfilesResponse>("/money/profiles/deactivate", "POST")
      : apiJson<ProfilesResponse>(`/money/profiles/${profile.id}/activate`, "POST"))
      .then((ok) => {
        if (!ok) setData(previous);
      });
  };

  const remove = (profile: StyleProfile) => {
    if (!window.confirm(`Delete the "${profile.name}" profile?`)) return;
    run(profile.id, () => apiJson<ProfilesResponse>(`/money/profiles/${profile.id}`, "DELETE"), "Profile deleted");
  };

  const atLimit = data?.limit != null && data.profiles.length >= data.limit;
  const unusedPresets = data?.presets.filter(
    (preset) => !data.profiles.some((profile) => profile.name.toLowerCase() === preset.name.toLowerCase()),
  ) ?? [];

  return (
    <section aria-labelledby="style-profiles" className="rounded-2xl border bg-card p-4 sm:p-6">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="style-profiles" className="flex items-center gap-2 font-semibold">
            <UserRoundCog className="size-4 text-muted-foreground" aria-hidden />
            Style profiles
          </h3>
          <p className="mt-1 text-sm text-muted-foreground">
            Switch between moods like Work and Weekend. The active one steers your outfit ideas.
          </p>
        </div>
        {data && data.plan === "free" && <Badge variant="outline">Free: 1 profile</Badge>}
        {data && data.plan === "pro" && <Badge variant="pro"><Crown />Unlimited</Badge>}
      </div>

      {failed ? (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-dashed p-4 text-sm">
          <span className="text-muted-foreground">Couldn't load your profiles.</span>
          <Button size="sm" variant="outline" onClick={load}>Try again</Button>
        </div>
      ) : !data ? (
        <div aria-busy="true" aria-label="Loading" className="space-y-2">
          {Array.from({ length: 2 }, (_, index) => <div key={index} className="h-16 rounded-xl skeleton" />)}
        </div>
      ) : (
        <div className="space-y-3">
          {data.profiles.length === 0 && !draft && (
            <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">
              No profiles yet. Start from one below or write your own.
            </p>
          )}
          <ul className="space-y-2">
            {data.profiles.map((profile) => (
              draft?.id === profile.id ? (
                <li key={profile.id}>
                  <ProfileForm draft={draft} busy={busy === "form"} onChange={setDraft} onSubmit={save} onCancel={() => setDraft(null)} />
                </li>
              ) : (
                <li key={profile.id}
                  className={`flex items-center gap-3 rounded-xl border p-3 transition-colors ${profile.is_active ? "border-indigo-400/60 bg-indigo-500/10" : ""}`}>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={profile.is_active}
                    aria-label={`${profile.is_active ? "Turn off" : "Turn on"} ${profile.name}`}
                    disabled={busy === profile.id}
                    onClick={() => toggle(profile)}
                    className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60 ${
                      profile.is_active ? "bg-indigo-500" : "bg-muted"
                    }`}
                  >
                    <span className={`inline-block size-5 rounded-full bg-white shadow transition-transform ${profile.is_active ? "translate-x-5" : "translate-x-0.5"}`} />
                  </button>
                  <div className="min-w-0 grow">
                    <p className="flex items-center gap-2 text-sm font-semibold">
                      {profile.name}
                      {profile.is_active && <Badge variant="success"><Check />Active</Badge>}
                      {profile.locked && <Badge variant="outline" title="Needs Pro"><Lock />Pro</Badge>}
                    </p>
                    {profile.description && <p className="text-xs text-muted-foreground truncate">{profile.description}</p>}
                  </div>
                  <Button size="icon-sm" variant="ghost" aria-label={`Edit ${profile.name}`}
                    onClick={() => setDraft({ id: profile.id, name: profile.name, description: profile.description ?? "" })}>
                    <Pencil />
                  </Button>
                  <Button size="icon-sm" variant="ghost" aria-label={`Delete ${profile.name}`} disabled={busy === profile.id}
                    onClick={() => remove(profile)}>
                    <Trash2 />
                  </Button>
                </li>
              )
            ))}
          </ul>

          {draft && draft.id === null ? (
            <ProfileForm draft={draft} busy={busy === "form"} onChange={setDraft} onSubmit={save} onCancel={() => setDraft(null)} />
          ) : (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              {unusedPresets.map((preset) => (
                <button
                  key={preset.name}
                  type="button"
                  onClick={() => setDraft({ id: null, name: preset.name, description: preset.description })}
                  className="inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {atLimit ? <Lock className="size-3" aria-hidden /> : <Plus className="size-3" aria-hidden />}
                  {preset.name}
                </button>
              ))}
              <Button size="sm" variant="outline" onClick={() => setDraft({ id: null, name: "", description: "" })}>
                {atLimit ? <Lock /> : <Plus />}
                Custom profile
              </Button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
