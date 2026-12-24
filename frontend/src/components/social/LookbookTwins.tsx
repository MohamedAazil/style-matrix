import OutfitCollage from "@/components/social/OutfitCollage";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, SkeletonGrid } from "@/components/ui/page-states";
import { useApi } from "@/hooks/useApi";
import { ApiError, errorMessage } from "@/lib/apiError";
import type { PublicProfileSettings, TwinPost, TwinsResponse } from "@/lib/social/types";
import { ExternalLink, Shirt, Sparkles, Users } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";

type State =
  | { kind: "loading" }
  | { kind: "opt_in" }
  | { kind: "error"; message: string }
  | { kind: "ready"; twins: TwinsResponse; feed: TwinPost[] };

const initial = (value: string) => value.trim().charAt(0).toUpperCase() || "?";

function Avatar({ name, url }: { name: string; url: string | null }) {
  if (url) return <img loading="lazy" decoding="async" src={url} alt="" className="size-10 rounded-full object-cover" />;
  return (
    <span aria-hidden className="grid size-10 place-items-center rounded-full bg-linear-to-br from-indigo-500 to-rose-500 text-sm font-bold text-white">
      {initial(name)}
    </span>
  );
}

export default function LookbookTwins({ profile, onOpenProfile }: { profile: PublicProfileSettings; onOpenProfile: () => void }) {
  const { apiJson, isReady } = useApi();
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(() => {
    Promise.all([
      apiJson<TwinsResponse>("/social/twins"),
      apiJson<{ results: TwinPost[] }>("/social/twins/feed"),
    ])
      .then(([twins, feed]) => setState({ kind: "ready", twins, feed: feed.results }))
      .catch((error) => {
        if (error instanceof ApiError && error.status === 403) setState({ kind: "opt_in" });
        else setState({ kind: "error", message: errorMessage(error, "Couldn't load your style twins.") });
      });
  }, [apiJson]);

  useEffect(() => {
    if (isReady) load();
  }, [isReady, load, profile.show_in_twins]);

  if (state.kind === "loading") return <SkeletonGrid count={3} />;

  if (state.kind === "opt_in") {
    return (
      <EmptyState
        icon={Users}
        title="Find people who dress like you"
        description="Style twins compares the overall style of your wardrobe with others who opted in. Make your lookbook public and turn on style twins to join. You can leave at any time."
      >
        <Button size="sm" onClick={onOpenProfile}>Set up my profile</Button>
      </EmptyState>
    );
  }

  if (state.kind === "error") {
    return (
      <EmptyState icon={Users} title="Couldn't load style twins" description={state.message}>
        <Button size="sm" variant="secondary" onClick={() => { setState({ kind: "loading" }); load(); }}>Try again</Button>
      </EmptyState>
    );
  }

  const { twins, feed } = state;
  if (twins.wardrobe_size < twins.min_items_for_twins) {
    const missing = twins.min_items_for_twins - twins.wardrobe_size;
    return (
      <EmptyState
        icon={Shirt}
        title="Add a few more clothes"
        description={`We need at least ${twins.min_items_for_twins} pieces to understand your style. Add ${missing} more to find your twins.`}
      >
        <Button size="sm" asChild><Link to="/upload">Add clothes</Link></Button>
      </EmptyState>
    );
  }

  return (
    <div className="space-y-10 pb-8">
      <section aria-labelledby="twins-heading">
        <h3 id="twins-heading" className="mb-1 text-lg font-semibold">Your style twins</h3>
        <p className="mb-4 text-sm text-muted-foreground">People whose wardrobes feel closest to yours.</p>
        {twins.results.length === 0 ? (
          <EmptyState icon={Users} title="No twins yet" description="Nobody with a similar wardrobe has opted in yet. Check back soon." />
        ) : (
          <ul className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
            {twins.results.map((twin) => {
              const name = twin.display_name || twin.handle;
              return (
                <li key={twin.handle}>
                  <a
                    href={twin.url}
                    target="_blank"
                    rel="noreferrer"
                    className="group flex h-full flex-col overflow-hidden rounded-2xl border bg-card transition hover:border-indigo-400/60"
                    aria-label={`Open ${name}'s lookbook, ${twin.match}% match, in a new tab`}
                  >
                    <div className="flex items-center gap-3 px-4 py-3">
                      <Avatar name={name} url={twin.avatar_url} />
                      <div className="min-w-0 grow">
                        <p className="truncate text-sm font-semibold">{name}</p>
                        <p className="truncate text-xs text-muted-foreground">@{twin.handle}</p>
                      </div>
                      <Badge variant="pro">{twin.match}% match</Badge>
                    </div>
                    <div className="h-1.5 mx-4 rounded-full bg-muted overflow-hidden" aria-hidden>
                      <div className="h-full rounded-full bg-linear-to-r from-indigo-500 to-rose-500" style={{ width: `${twin.match}%` }} />
                    </div>
                    {twin.preview.length > 0 ? (
                      <OutfitCollage items={twin.preview} className="mt-3" />
                    ) : (
                      <p className="px-4 py-6 text-center text-xs text-muted-foreground">No outfits shared yet</p>
                    )}
                    <span className="mt-auto flex items-center gap-1.5 px-4 py-3 text-xs font-medium text-brand group-hover:text-brand-soft">
                      View lookbook <ExternalLink className="size-3" />
                    </span>
                  </a>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-labelledby="feed-heading">
        <h3 id="feed-heading" className="mb-1 flex items-center gap-2 text-lg font-semibold">
          <Sparkles className="size-4 text-brand" /> People like you wore this
        </h3>
        <p className="mb-4 text-sm text-muted-foreground">Recent outfits from your closest twins, for fresh ideas with clothes like yours.</p>
        {feed.length === 0 ? (
          <EmptyState icon={Sparkles} title="Nothing here yet" description="When your twins add outfits to their lookbooks, they show up here." />
        ) : (
          <ul className="columns-1 sm:columns-2 xl:columns-3 gap-4 [&>li]:mb-4">
            {feed.map((post, index) => (
              <li key={`${post.handle}-${index}`} className="break-inside-avoid overflow-hidden rounded-2xl border bg-card">
                <OutfitCollage items={post.items} />
                <div className="px-4 py-3">
                  {post.caption && <p className="text-sm">{post.caption}</p>}
                  <a href={`/p/u/${post.handle}`} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
                    @{post.handle} · {post.match}% match
                  </a>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
