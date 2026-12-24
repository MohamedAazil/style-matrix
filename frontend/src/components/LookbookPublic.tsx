import PublicLayout from "@/components/PublicLayout";
import OutfitCollage from "@/components/social/OutfitCollage";
import { Button } from "@/components/ui/button";
import { EmptyState, PageLoading } from "@/components/ui/page-states";
import { ApiError, errorMessage } from "@/lib/apiError";
import { publicJson } from "@/lib/publicApi";
import type { PublicLookbook } from "@/lib/social/types";
import { BookImage, Lock } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

type State =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; message: string }
  | { kind: "ready"; lookbook: PublicLookbook };

// Public page: shows only what the owner chose to publish (outfit photos and captions)
export default function LookbookPublic() {
  const { handle = "" } = useParams();
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(() => {
    publicJson<PublicLookbook>(`/social/u/${encodeURIComponent(handle)}`)
      .then((lookbook) => setState({ kind: "ready", lookbook }))
      .catch((error) => {
        if (error instanceof ApiError && error.status === 404) setState({ kind: "missing" });
        else setState({ kind: "error", message: errorMessage(error, "Couldn't load this lookbook.") });
      });
  }, [handle]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    const previous = document.title;
    if (state.kind === "ready") {
      const name = state.lookbook.display_name || `@${state.lookbook.handle}`;
      document.title = `${name}'s lookbook · Style Matrix`;
    } else {
      document.title = "Lookbook · Style Matrix";
    }
    return () => { document.title = previous; };
  }, [state]);

  if (state.kind === "loading") return <PublicLayout><PageLoading /></PublicLayout>;

  if (state.kind === "missing") {
    return (
      <PublicLayout>
        <EmptyState icon={Lock} title="This lookbook is private or doesn't exist" description="Check the link, or ask its owner to make their lookbook public.">
          <Button asChild size="sm"><Link to="/login">Create your own lookbook</Link></Button>
        </EmptyState>
      </PublicLayout>
    );
  }

  if (state.kind === "error") {
    return (
      <PublicLayout>
        <EmptyState icon={BookImage} title="Couldn't load this lookbook" description={state.message}>
          <Button size="sm" variant="secondary" onClick={() => { setState({ kind: "loading" }); load(); }}>Try again</Button>
        </EmptyState>
      </PublicLayout>
    );
  }

  const { lookbook } = state;
  const name = lookbook.display_name || lookbook.handle;

  return (
    <PublicLayout>
      <section className="mb-8 flex flex-col items-center text-center sm:flex-row sm:items-center sm:text-left gap-4">
        {lookbook.avatar_url ? (
          <img loading="lazy" decoding="async" src={lookbook.avatar_url} alt="" className="size-20 rounded-full object-cover ring-2 ring-border" />
        ) : (
          <span aria-hidden className="grid size-20 shrink-0 place-items-center rounded-full bg-linear-to-br from-indigo-500 to-rose-500 text-3xl font-bold text-white">
            {name.charAt(0).toUpperCase()}
          </span>
        )}
        <div className="min-w-0">
          <h1 className="text-2xl font-bold tracking-tight">{name}</h1>
          <p className="text-sm text-muted-foreground">@{lookbook.handle}</p>
          {lookbook.bio && <p className="mt-2 max-w-xl whitespace-pre-line text-sm">{lookbook.bio}</p>}
          <p className="mt-2 text-xs text-muted-foreground">
            {lookbook.entries.length} outfit{lookbook.entries.length === 1 ? "" : "s"}
          </p>
        </div>
      </section>

      {lookbook.entries.length === 0 ? (
        <EmptyState icon={BookImage} title="No outfits yet" description={`${name} hasn't added any outfits to their lookbook yet.`} />
      ) : (
        <ul className="columns-1 sm:columns-2 gap-4 [&>li]:mb-4">
          {lookbook.entries.map((entry, index) => (
            <li key={index} className="break-inside-avoid overflow-hidden rounded-2xl border bg-card">
              <OutfitCollage items={entry.items} />
              <div className="px-4 py-3">
                <p className="text-sm font-semibold">{entry.name}</p>
                {entry.caption && <p className="mt-1 text-sm text-muted-foreground">{entry.caption}</p>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </PublicLayout>
  );
}
