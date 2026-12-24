import LookbookEntries from "@/components/social/LookbookEntries";
import LookbookProfileForm from "@/components/social/LookbookProfileForm";
import LookbookTwins from "@/components/social/LookbookTwins";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, PageHeader, PageLoading } from "@/components/ui/page-states";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import type { PublicProfileSettings } from "@/lib/social/types";
import { BookImage, ExternalLink, Globe, Lock, UserRound, Users } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

const TABS = [
  { id: "lookbook", label: "My lookbook", icon: BookImage },
  { id: "twins", label: "Style twins", icon: Users },
  { id: "profile", label: "Profile & privacy", icon: UserRound },
] as const;

type TabId = (typeof TABS)[number]["id"];

const isTab = (value: string | null): value is TabId => TABS.some((tab) => tab.id === value);

export default function Lookbook() {
  const { apiJson, isReady } = useApi();
  const [params, setParams] = useSearchParams();
  const [profile, setProfile] = useState<PublicProfileSettings | null>(null);
  const [error, setError] = useState("");

  const requested = params.get("tab");
  const tab: TabId = isTab(requested) ? requested : "lookbook";
  const selectTab = (id: TabId) => setParams(id === "lookbook" ? {} : { tab: id }, { replace: true });

  const load = useCallback(() => {
    apiJson<PublicProfileSettings>("/social/profile")
      .then((data) => { setProfile(data); setError(""); })
      .catch((err) => setError(errorMessage(err, "Couldn't load your lookbook settings.")));
  }, [apiJson]);

  useEffect(() => {
    if (isReady) load();
  }, [isReady, load]);

  const header = (
    <PageHeader title="Lookbook" description="Share your favourite outfits on a public page and meet people with similar style.">
      {profile?.exists && profile.is_public ? (
        <div className="flex items-center gap-2">
          <Badge variant="success"><Globe /> Public</Badge>
          <Button size="sm" variant="secondary" asChild>
            <a href={`/p/u/${profile.handle}`} target="_blank" rel="noreferrer"><ExternalLink /> View page</a>
          </Button>
        </div>
      ) : profile ? (
        <Badge variant="outline"><Lock /> Private</Badge>
      ) : null}
    </PageHeader>
  );

  if (error) {
    return (
      <div>
        {header}
        <EmptyState icon={BookImage} title="Something went wrong" description={error}>
          <Button size="sm" variant="secondary" onClick={load}>Try again</Button>
        </EmptyState>
      </div>
    );
  }

  if (!profile) {
    return (
      <div>
        {header}
        <PageLoading />
      </div>
    );
  }

  return (
    <div>
      {header}

      {!profile.exists && tab !== "profile" && (
        <div className="mb-6 flex flex-col gap-3 rounded-2xl border border-indigo-400/30 bg-indigo-500/10 p-4 sm:flex-row sm:items-center">
          <p className="grow text-sm">
            Your lookbook is private until you choose a handle and make it public. Only outfit photos are ever shown.
          </p>
          <Button size="sm" onClick={() => selectTab("profile")}>Set up profile</Button>
        </div>
      )}

      <div role="tablist" aria-label="Lookbook sections" className="mb-6 flex gap-1 overflow-x-auto rounded-xl border bg-card p-1">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            id={`lookbook-tab-${id}`}
            role="tab"
            type="button"
            aria-selected={tab === id}
            aria-controls={`lookbook-panel-${id}`}
            onClick={() => selectTab(id)}
            className={`flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm font-medium transition ${
              tab === id ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            <Icon className="size-4" /> {label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`lookbook-panel-${tab}`} aria-labelledby={`lookbook-tab-${tab}`}>
        {tab === "lookbook" && <LookbookEntries />}
        {tab === "twins" && <LookbookTwins profile={profile} onOpenProfile={() => selectTab("profile")} />}
        {tab === "profile" && (
          <LookbookProfileForm
            key={`${profile.exists}-${profile.handle}`}
            profile={profile}
            onSaved={setProfile}
            onDeleted={load}
          />
        )}
      </div>
    </div>
  );
}
