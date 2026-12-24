import { ImpactCard } from "@/components/moat/ImpactCard";
import PublicLayout from "@/components/PublicLayout";
import { Button } from "@/components/ui/button";
import { EmptyState, PageLoading } from "@/components/ui/page-states";
import { ApiError } from "@/lib/apiError";
import type { PublicImpact } from "@/lib/moat/types";
import { publicJson } from "@/lib/publicApi";
import { Leaf, Link2Off } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

// Public page: no login, and it must show only what the share link was made for
export default function ImpactShared() {
  const { token = "" } = useParams();
  const [data, setData] = useState<PublicImpact | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "missing" | "error">("loading");

  useEffect(() => {
    let isCurrent = true;
    publicJson<PublicImpact>(`/moat/impact/${encodeURIComponent(token)}`)
      .then((response) => {
        if (!isCurrent) return;
        setData(response);
        setState("ready");
      })
      .catch((error) => {
        if (!isCurrent) return;
        setState(error instanceof ApiError && error.status === 404 ? "missing" : "error");
      });
    return () => {
      isCurrent = false;
    };
  }, [token]);

  return (
    <PublicLayout>
      {state === "loading" && <PageLoading />}
      {state === "missing" && (
        <EmptyState icon={Link2Off} title="This link has been turned off" description="The owner stopped sharing this impact card, or the link is wrong.">
          <Button asChild><Link to="/login">Track your own wardrobe</Link></Button>
        </EmptyState>
      )}
      {state === "error" && (
        <EmptyState icon={Leaf} title="Couldn't load this card" description="Please try again in a moment." />
      )}
      {state === "ready" && data && (
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight md:text-3xl">Wardrobe impact</h1>
            <p className="mt-1 text-sm text-muted-foreground">What rewearing clothes has saved, instead of buying new.</p>
          </div>
          <ImpactCard data={data} />
          <p className="text-xs text-muted-foreground">{data.methodology}</p>
          <div className="rounded-2xl border bg-card/60 p-5 text-center">
            <p className="font-semibold">Make the most of what you already own</p>
            <p className="mt-1 text-sm text-muted-foreground">Style Matrix suggests outfits from your own wardrobe and tracks every rewear.</p>
            <Button asChild className="mt-4"><Link to="/login">Start for free</Link></Button>
          </div>
        </div>
      )}
    </PublicLayout>
  );
}
