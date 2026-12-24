import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState, PageHeader, PageLoading } from "@/components/ui/page-states";
import BodyPhotos from "@/components/vision/BodyPhotos";
import OutfitBoard, { type BoardItem } from "@/components/vision/OutfitBoard";
import WardrobePicker from "@/components/vision/WardrobePicker";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { getCategoryName } from "@/lib/categories";
import { featureMode, useFeatures } from "@/lib/features";
import { cn } from "@/lib/utils";
import { isRenderable } from "@/lib/vision/slots";
import { isActiveJob, type BodyPhoto, type PickerItem, type TryOnJob, type TryOnStatusResponse } from "@/lib/vision/types";
import type { SavedOutfit } from "@/types";
import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, Bookmark, Download, Images, Info, Loader2, RotateCcw, Shirt, Sparkles, Trash2, Wand2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

const POLL_MS = 3000;
type Source = "saved" | "pieces";

const STATUS_TEXT: Record<TryOnJob["status"], string> = {
  queued: "Queued",
  processing: "Rendering",
  succeeded: "Ready",
  failed: "Failed",
  not_configured: "Preview",
};

function UsageChip({ status }: { status: TryOnStatusResponse | null }) {
  if (!status) return null;
  const { plan, limit, used } = status.usage;
  if (!status.configured) {
    return (
      <Badge variant="outline" title="Rendered try-ons aren't set up on this server, so outfits are shown as a flat-lay preview.">
        <Info /> Preview mode
      </Badge>
    );
  }
  if (limit === null) return <Badge variant="pro">{plan === "pro" ? "Pro" : plan} · unlimited try-ons</Badge>;
  const left = Math.max(0, limit - used);
  return (
    <Badge variant={left === 0 ? "destructive" : "secondary"}>
      {left} of {limit} try-ons left this month
    </Badge>
  );
}

function JobStage({ job, onRetry, busy }: { job: TryOnJob; onRetry: () => void; busy: boolean }) {
  const boardItems: BoardItem[] = job.items;
  if (job.status === "not_configured") {
    return (
      <div className="space-y-3">
        <OutfitBoard items={boardItems} personUrl={job.person_image_url} />
        <p className="flex items-start gap-2 text-xs text-muted-foreground">
          <Info className="mt-0.5 size-3.5 shrink-0" />
          This is a flat-lay preview of the outfit. Photo-real renders on your own photo appear here once try-on rendering is enabled.
        </p>
      </div>
    );
  }
  if (job.status === "succeeded" && job.result_url) {
    return (
      <div className="space-y-3">
        <motion.img
          initial={{ opacity: 0, scale: 0.98 }}
          animate={{ opacity: 1, scale: 1 }}
          src={job.result_url}
          alt="You wearing the outfit"
          className="aspect-[3/4] w-full rounded-2xl bg-muted object-cover"
        />
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" size="sm">
            <a href={job.result_url} target="_blank" rel="noreferrer" download>
              <Download /> Open full size
            </a>
          </Button>
        </div>
      </div>
    );
  }
  if (job.status === "failed") {
    return (
      <div className="flex aspect-[3/4] w-full flex-col items-center justify-center gap-3 rounded-2xl border border-dashed p-6 text-center">
        <AlertCircle className="size-9 text-danger" />
        <p className="font-medium">The render didn't work</p>
        <p className="max-w-xs text-sm text-muted-foreground">{job.error || "Try again, or use a clearer full-body photo."}</p>
        <Button size="sm" onClick={onRetry} disabled={busy}>
          <RotateCcw /> Try again
        </Button>
      </div>
    );
  }
  return (
    <div className="relative aspect-[3/4] w-full overflow-hidden rounded-2xl bg-muted" aria-live="polite" aria-busy="true">
      <img src={job.person_image_url} alt="" className="h-full w-full object-cover opacity-50 blur-[1px]" />
      <div className="absolute inset-0 bg-linear-to-b from-transparent via-indigo-500/25 to-transparent animate-[pulse_2s_ease-in-out_infinite]" />
      <motion.div
        className="absolute inset-x-0 h-24 bg-linear-to-b from-transparent via-white/30 to-transparent"
        initial={{ top: "-20%" }}
        animate={{ top: "110%" }}
        transition={{ duration: 2.2, repeat: Infinity, ease: "linear" }}
      />
      <div className="absolute inset-x-0 bottom-0 flex items-center gap-2 bg-black/60 px-4 py-3 text-sm text-white">
        <Loader2 className="size-4 animate-spin" />
        {job.status === "queued" ? "Waiting for a free renderer..." : "Dressing you up... this takes about a minute"}
      </div>
    </div>
  );
}

export default function TryOn() {
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const { data: features } = useFeatures();
  const [searchParams, setSearchParams] = useSearchParams();

  const [status, setStatus] = useState<TryOnStatusResponse | null>(null);
  const [photos, setPhotos] = useState<BodyPhoto[]>([]);
  const [photoId, setPhotoId] = useState<number | null>(null);
  const [saved, setSaved] = useState<SavedOutfit[]>([]);
  const [jobs, setJobs] = useState<TryOnJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  const initialItems = useMemo(
    () => (searchParams.get("items") || "").split(",").map(Number).filter((id) => Number.isInteger(id) && id > 0),
    // Read once on arrival
    // eslint-disable-next-line react-hooks/exhaustive-deps
    []
  );
  const [source, setSource] = useState<Source>(initialItems.length ? "pieces" : "saved");
  const [savedId, setSavedId] = useState<number | null>(null);
  const [pieceIds, setPieceIds] = useState<number[]>(initialItems);
  const [knownItems, setKnownItems] = useState<Record<number, BoardItem>>({});

  const [current, setCurrent] = useState<TryOnJob | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [viewing, setViewing] = useState<TryOnJob | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError("");
    try {
      const [statusData, photoData, savedData, jobData] = await Promise.all([
        apiJson<TryOnStatusResponse>("/vision/tryon/status"),
        apiJson<{ results: BodyPhoto[] }>("/vision/body-photos"),
        apiJson<{ results: SavedOutfit[] }>("/wardrobe/saved-outfits"),
        apiJson<{ results: TryOnJob[] }>("/vision/tryon/jobs?limit=24"),
      ]);
      setStatus(statusData);
      setPhotos(photoData.results);
      setPhotoId((id) => id ?? photoData.results.find((p) => p.is_default)?.id ?? photoData.results[0]?.id ?? null);
      setSaved(savedData.results);
      setSavedId((id) => id ?? (initialItems.length ? null : savedData.results[0]?.id ?? null));
      setJobs(jobData.results);
      const active = jobData.results.find(isActiveJob);
      if (active) setCurrent((job) => job ?? active);
    } catch (error) {
      setLoadError(errorMessage(error, "Couldn't load try-on."));
    } finally {
      setLoading(false);
    }
  }, [apiJson, initialItems.length]);

  useEffect(() => {
    if (isReady) load();
  }, [isReady, load]);

  // The ?items= link has been consumed; keep the URL clean
  useEffect(() => {
    if (searchParams.has("items")) {
      searchParams.delete("items");
      setSearchParams(searchParams, { replace: true });
    }
  }, [searchParams, setSearchParams]);

  // Poll the job while it renders
  useEffect(() => {
    if (!current || !isActiveJob(current)) return;
    const timer = window.setTimeout(async () => {
      try {
        const next = await apiJson<TryOnJob>(`/vision/tryon/jobs/${current.id}`);
        setCurrent(next);
        setJobs((list) => list.map((job) => (job.id === next.id ? next : job)));
        if (next.status === "succeeded") showToast("Your try-on is ready.");
        if (next.status === "failed") showToast("The try-on couldn't be rendered.", { isError: true });
      } catch {
        // A missed poll is retried on the next tick
        setCurrent((job) => (job ? { ...job } : job));
      }
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [current, apiJson, showToast]);

  const rememberItems = useCallback((items: PickerItem[]) => {
    setKnownItems((known) => {
      const next = { ...known };
      for (const item of items) next[item.id] = { id: item.id, url: item.image_url, category: item.category, name: item.name };
      return next;
    });
  }, []);

  const selectedSaved = saved.find((outfit) => outfit.id === savedId) ?? null;
  const selectionItems: BoardItem[] = source === "saved"
    ? selectedSaved?.items ?? []
    : pieceIds.map((id) => knownItems[id]).filter((item): item is BoardItem => !!item);
  const renderable = selectionItems.some((item) => isRenderable(item.category));
  const selectedPhoto = photos.find((photo) => photo.id === photoId) ?? null;
  const notConfigured = status ? !status.configured : featureMode(features, "try_on") === "not_configured";

  const canSubmit = !!selectedPhoto && (source === "saved" ? !!selectedSaved : pieceIds.length > 0) && (renderable || selectionItems.length === 0);

  const submit = async (retryOf?: TryOnJob) => {
    setSubmitting(true);
    try {
      const body = retryOf
        ? { item_ids: retryOf.item_ids, body_photo_id: retryOf.body_photo_id ?? undefined, person_image_url: retryOf.body_photo_id ? undefined : retryOf.person_image_url }
        : {
            ...(source === "saved" ? { saved_outfit_id: savedId } : { item_ids: pieceIds }),
            body_photo_id: photoId,
          };
      const job = await apiJson<TryOnJob>("/vision/tryon/jobs", "POST", body);
      setCurrent(job);
      setJobs((list) => [job, ...list]);
      if (job.status !== "not_configured") {
        setStatus((s) => (s ? { ...s, usage: { ...s.usage, used: s.usage.used + (job.status === "failed" ? 0 : 1) } } : s));
      }
      document.getElementById("tryon-stage")?.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      // 402s open the upgrade dialog on their own
      showToast(errorMessage(error, "Couldn't start the try-on."), { isError: true });
    } finally {
      setSubmitting(false);
    }
  };

  const removeJob = async (job: TryOnJob) => {
    const previous = jobs;
    setJobs((list) => list.filter((j) => j.id !== job.id));
    if (current?.id === job.id) setCurrent(null);
    setViewing(null);
    try {
      await apiJson(`/vision/tryon/jobs/${job.id}`, "DELETE");
    } catch (error) {
      setJobs(previous);
      showToast(errorMessage(error, "Couldn't delete it."), { isError: true });
    }
  };

  if (loading) return <PageLoading />;
  if (loadError) {
    return (
      <div className="max-w-5xl">
        <PageHeader title="Try-on" />
        <EmptyState icon={AlertCircle} title="Something went wrong" description={loadError}>
          <Button onClick={load}><RotateCcw /> Retry</Button>
        </EmptyState>
      </div>
    );
  }

  return (
    <div className="max-w-6xl pb-10">
      <PageHeader title="Try-on" description="See an outfit on you before you put it on.">
        <UsageChip status={status} />
      </PageHeader>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        {/* Left: choose photo and outfit */}
        <div className="space-y-6 min-w-0">
          <section aria-labelledby="photo-heading" className="rounded-2xl border bg-card p-4 md:p-5">
            <div className="mb-3 flex items-baseline justify-between gap-3">
              <h3 id="photo-heading" className="font-semibold">1. Your photo</h3>
              <span className="text-xs text-muted-foreground">Full body, facing the camera</span>
            </div>
            <BodyPhotos photos={photos} selectedId={photoId} onSelect={setPhotoId} onChange={setPhotos} />
          </section>

          <section aria-labelledby="outfit-heading" className="rounded-2xl border bg-card p-4 md:p-5">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <h3 id="outfit-heading" className="font-semibold">2. The outfit</h3>
              <div role="tablist" aria-label="Outfit source" className="inline-flex rounded-lg border p-0.5 text-sm">
                {([["saved", "Saved outfits", Bookmark], ["pieces", "Pick pieces", Shirt]] as const).map(([value, label, Icon]) => (
                  <button
                    key={value}
                    role="tab"
                    aria-selected={source === value}
                    onClick={() => setSource(value)}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 transition-colors",
                      source === value ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Icon className="size-3.5" /> {label}
                  </button>
                ))}
              </div>
            </div>

            {source === "saved" ? (
              saved.length === 0 ? (
                <EmptyState icon={Bookmark} title="No saved outfits yet" description="Save an outfit from Outfit Ideas, or pick pieces yourself.">
                  <div className="flex flex-wrap justify-center gap-2">
                    <Button asChild size="sm" variant="outline"><Link to="/outfits">Get outfit ideas</Link></Button>
                    <Button size="sm" onClick={() => setSource("pieces")}>Pick pieces</Button>
                  </div>
                </EmptyState>
              ) : (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                  {saved.map((outfit) => (
                    <button
                      key={outfit.id}
                      type="button"
                      aria-pressed={savedId === outfit.id}
                      onClick={() => setSavedId(outfit.id)}
                      className={cn(
                        "overflow-hidden rounded-xl border-2 text-left transition-all",
                        savedId === outfit.id ? "border-indigo-400 ring-2 ring-indigo-400/30" : "border-transparent hover:border-border"
                      )}
                    >
                      <OutfitBoard items={outfit.items} label={null} compact className="rounded-none" />
                      <span className="block truncate px-2 py-1.5 text-sm font-medium">{outfit.name}</span>
                    </button>
                  ))}
                </div>
              )
            ) : (
              <WardrobePicker
                selected={pieceIds}
                onItemsLoaded={rememberItems}
                onToggle={(item) => {
                  rememberItems([item]);
                  setPieceIds((ids) => (ids.includes(item.id) ? ids.filter((id) => id !== item.id) : [...ids, item.id]));
                }}
              />
            )}
          </section>
        </div>

        {/* Right: preview and result */}
        <aside id="tryon-stage" className="space-y-4 lg:sticky lg:top-6 lg:self-start scroll-mt-6">
          <div className="rounded-2xl border bg-card p-4">
            <AnimatePresence mode="wait">
              <motion.div key={current ? `job-${current.id}-${current.status}` : "draft"} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                {current ? (
                  <JobStage job={current} busy={submitting} onRetry={() => submit(current)} />
                ) : (
                  <OutfitBoard
                    items={selectionItems}
                    personUrl={selectedPhoto?.image_url}
                    label={notConfigured ? "Outfit board preview" : "Your selection"}
                  />
                )}
              </motion.div>
            </AnimatePresence>

            {selectionItems.length > 0 && !current && (
              <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Pieces in this outfit">
                {selectionItems.map((item) => (
                  <li key={item.id}>
                    <Badge variant={isRenderable(item.category) ? "secondary" : "outline"} title={isRenderable(item.category) ? undefined : "Shown on the board only; renders cover tops, bottoms and dresses"}>
                      {item.name || getCategoryName(item.category)}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}

            <div className="mt-4 flex gap-2">
              {current && (
                <Button variant="outline" onClick={() => setCurrent(null)} className="shrink-0">
                  New try-on
                </Button>
              )}
              <Button size="lg" className="h-11 grow" disabled={!canSubmit || submitting || (!!current && isActiveJob(current))} onClick={() => submit()}>
                {submitting ? <Loader2 className="animate-spin" /> : notConfigured ? <Sparkles /> : <Wand2 />}
                {notConfigured ? "Build outfit board" : "Try it on"}
              </Button>
            </div>
            {!selectedPhoto && <p className="mt-2 text-xs text-muted-foreground">Add a full-body photo to start.</p>}
            {selectedPhoto && selectionItems.length > 0 && !renderable && (
              <p className="mt-2 text-xs text-warning">Add a top, bottom or dress: shoes and accessories can't be rendered on their own.</p>
            )}
          </div>
        </aside>
      </div>

      <section aria-labelledby="gallery-heading" className="mt-10">
        <div className="mb-4 flex items-center gap-2">
          <Images className="size-5 text-muted-foreground" />
          <h3 id="gallery-heading" className="text-lg font-semibold">Your try-ons</h3>
          <span className="text-sm text-muted-foreground">({jobs.length})</span>
        </div>
        {jobs.length === 0 ? (
          <EmptyState icon={Images} title="No try-ons yet" description="Your renders and outfit boards will collect here." />
        ) : (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {jobs.map((job) => (
              <button
                key={job.id}
                type="button"
                onClick={() => setViewing(job)}
                className="group relative overflow-hidden rounded-xl border bg-card text-left transition-transform hover:-translate-y-0.5"
              >
                {job.status === "succeeded" && job.result_url ? (
                  <img src={job.result_url} alt="Try-on result" loading="lazy" className="aspect-[3/4] w-full object-cover" />
                ) : (
                  <OutfitBoard items={job.items} label={null} compact className="rounded-none" />
                )}
                <span className="absolute right-2 top-2">
                  <Badge variant={job.status === "succeeded" ? "success" : job.status === "failed" ? "destructive" : job.status === "not_configured" ? "outline" : "warning"} className="bg-black/60 backdrop-blur">
                    {isActiveJob(job) && <Loader2 className="animate-spin" />}
                    {STATUS_TEXT[job.status]}
                  </Badge>
                </span>
                <span className="block px-2 py-1.5 text-xs text-muted-foreground">
                  {new Date(job.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })} · {job.items.length} pieces
                </span>
              </button>
            ))}
          </div>
        )}
      </section>

      <Dialog open={!!viewing} onOpenChange={(open) => !open && setViewing(null)}>
        <DialogContent className="max-w-md">
          {viewing && (
            <>
              <DialogHeader>
                <DialogTitle>{viewing.status === "not_configured" ? "Outfit board" : "Try-on"}</DialogTitle>
                <DialogDescription>
                  {new Date(viewing.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                </DialogDescription>
              </DialogHeader>
              <JobStage job={viewing} busy={submitting} onRetry={() => { setViewing(null); submit(viewing); }} />
              <div className="mt-4 flex flex-wrap justify-between gap-2">
                <Button variant="outline" size="sm" onClick={() => { setCurrent(viewing); setViewing(null); document.getElementById("tryon-stage")?.scrollIntoView({ behavior: "smooth" }); }}>
                  Show above
                </Button>
                <Button variant="destructive" size="sm" onClick={() => removeJob(viewing)}>
                  <Trash2 /> Delete
                </Button>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
