import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import WardrobePicker from "@/components/vision/WardrobePicker";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { getCategoryName } from "@/lib/categories";
import { cn } from "@/lib/utils";
import type { PickerItem, SelfieCandidate, SelfieLog } from "@/lib/vision/types";
import { AnimatePresence, motion } from "framer-motion";
import { Camera, Check, CheckCircle2, ImageUp, Loader2, Plus, ScanFace, Sparkles, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { deleteImageFromSupabase, uploadImageToSupabase } from "../../helper";

type Step = "capture" | "analyzing" | "confirm" | "done";
type When = "today" | "yesterday" | "custom";

interface SelectedPiece {
  id: number;
  url: string;
  category: string;
  name: string | null;
}

const MAX_BYTES = 10 * 1024 * 1024;

function confidenceTone(confidence: number) {
  if (confidence >= 0.7) return { label: "Strong match", bar: "bg-emerald-400", text: "text-success" };
  if (confidence >= 0.4) return { label: "Likely", bar: "bg-indigo-400", text: "text-brand" };
  return { label: "Unsure", bar: "bg-zinc-500", text: "text-muted-foreground" };
}

function localDateInput(date: Date) {
  const offset = date.getTimezoneOffset() * 60000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 10);
}

function wornAtFor(when: When, customDate: string): string | undefined {
  if (when === "today") return undefined;
  const date = when === "yesterday" ? new Date(Date.now() - 86400000) : new Date(`${customDate}T12:00:00`);
  // Never in the future, even for a custom date of today
  return new Date(Math.min(date.getTime(), Date.now() - 1000)).toISOString();
}

function CandidateCard({ candidate, selected, onToggle }: { candidate: SelfieCandidate; selected: boolean; onToggle: () => void }) {
  const tone = confidenceTone(candidate.confidence);
  const label = candidate.name || getCategoryName(candidate.category);
  const percent = Math.round(candidate.confidence * 100);
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-pressed={selected}
      aria-label={`${label}, ${percent}% confidence`}
      className={cn(
        "relative w-28 shrink-0 overflow-hidden rounded-xl border-2 bg-card text-left transition-all sm:w-32",
        selected ? "border-indigo-400 ring-2 ring-indigo-400/30" : "border-transparent opacity-80 hover:opacity-100 hover:border-border"
      )}
    >
      <div className="aspect-square bg-tile">
        <img src={candidate.url} alt="" loading="lazy" className="h-full w-full object-contain" />
      </div>
      <div className="space-y-1 p-2">
        <p className="truncate text-xs font-medium">{label}</p>
        <div className="h-1 w-full overflow-hidden rounded-full bg-muted" aria-hidden>
          <div className={cn("h-full rounded-full", tone.bar)} style={{ width: `${Math.max(4, percent)}%` }} />
        </div>
        <p className={cn("text-[11px]", tone.text)}>{percent}% · {tone.label}</p>
      </div>
      {selected && (
        <span className="absolute right-1.5 top-1.5 flex size-5 items-center justify-center rounded-full bg-indigo-500 text-white">
          <Check className="size-3" />
        </span>
      )}
    </button>
  );
}

export default function LogSelfie() {
  const { apiFetch, apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const cameraRef = useRef<HTMLInputElement>(null);
  const libraryRef = useRef<HTMLInputElement>(null);

  const [step, setStep] = useState<Step>("capture");
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [log, setLog] = useState<SelfieLog | null>(null);
  const [selected, setSelected] = useState<Record<number, SelectedPiece>>({});
  const [when, setWhen] = useState<When>("today");
  const [customDate, setCustomDate] = useState(localDateInput(new Date()));
  const [saving, setSaving] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [recent, setRecent] = useState<SelfieLog[] | null>(null);

  const loadRecent = useCallback(async () => {
    try {
      const data = await apiJson<{ results: SelfieLog[] }>("/vision/selfie/logs?limit=12");
      setRecent(data.results.filter((entry) => entry.status === "confirmed"));
    } catch {
      setRecent([]);
    }
  }, [apiJson]);

  useEffect(() => {
    if (isReady) loadRecent();
  }, [isReady, loadRecent]);

  useEffect(() => () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
  }, [previewUrl]);

  const reset = () => {
    setStep("capture");
    setPreviewUrl(null);
    setLog(null);
    setSelected({});
    setWhen("today");
  };

  const analyze = async (file: File | undefined) => {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      showToast("That file isn't an image.", { isError: true });
      return;
    }
    if (file.size > MAX_BYTES) {
      showToast("That photo is over 10 MB. Try a smaller one.", { isError: true });
      return;
    }
    setPreviewUrl(URL.createObjectURL(file));
    setStep("analyzing");
    try {
      // Keeping the photo is nice to have: matching works without it
      let imageUrl: string | null = null;
      try {
        imageUrl = await uploadImageToSupabase(file, "selfies");
      } catch (error) {
        console.warn("Selfie photo wasn't stored", error);
      }
      const query = imageUrl ? `?image_url=${encodeURIComponent(imageUrl)}` : "";
      const response = await apiFetch(`/vision/selfie/analyze${query}`, {
        method: "POST",
        headers: { "Content-Type": file.type || "application/octet-stream" },
        body: file,
      });
      const result: SelfieLog = await response.json();
      const initial: Record<number, SelectedPiece> = {};
      for (const region of result.regions) {
        for (const candidate of region.candidates) {
          if (result.suggested_item_ids.includes(candidate.item_id)) {
            initial[candidate.item_id] = { id: candidate.item_id, url: candidate.url, category: candidate.category, name: candidate.name };
          }
        }
      }
      setLog(result);
      setSelected(initial);
      setStep("confirm");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't read that photo."), { isError: true });
      reset();
    }
  };

  const toggle = (piece: SelectedPiece) => {
    setSelected((current) => {
      const next = { ...current };
      if (next[piece.id]) delete next[piece.id];
      else next[piece.id] = piece;
      return next;
    });
  };

  const undo = async (entry: SelfieLog) => {
    try {
      await apiJson(`/vision/selfie/logs/${entry.id}/undo`, "POST");
      showToast("Wear undone.");
      setRecent((list) => list?.filter((item) => item.id !== entry.id) ?? list);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't undo."), { isError: true });
    }
  };

  const confirm = async () => {
    if (!log) return;
    setSaving(true);
    try {
      const result = await apiJson<SelfieLog>(`/vision/selfie/logs/${log.id}/confirm`, "POST", {
        item_ids: Object.keys(selected).map(Number),
        worn_at: wornAtFor(when, customDate),
      });
      setLog(result);
      setStep("done");
      setRecent((list) => [result, ...(list ?? [])]);
      showToast(`Logged ${result.confirmed_item_ids.length} ${result.confirmed_item_ids.length === 1 ? "piece" : "pieces"}. They're in the wash now.`, {
        action: { label: "Undo", onClick: () => { undo(result); reset(); } },
      });
    } catch (error) {
      showToast(errorMessage(error, "Couldn't log the outfit."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  const discard = async () => {
    if (log) {
      try {
        await apiJson(`/vision/selfie/logs/${log.id}/discard`, "POST");
        // Discarded selfies shouldn't stay reachable in the public bucket
        if (log.image_url) void deleteImageFromSupabase(log.image_url);
      } catch {
        // Nothing was logged, so a leftover pending row is harmless
      }
    }
    reset();
  };

  const selectedList = Object.values(selected);
  const anyCandidates = log?.regions.some((region) => region.candidates.length > 0);

  return (
    <div className="max-w-5xl pb-10">
      <PageHeader title="Log a selfie" description="Snap your outfit in the mirror and we'll log what you're wearing." />

      <input ref={cameraRef} type="file" accept="image/*" capture="environment" className="hidden"
        onChange={(event) => { analyze(event.target.files?.[0]); event.target.value = ""; }} />
      <input ref={libraryRef} type="file" accept="image/*" className="hidden"
        onChange={(event) => { analyze(event.target.files?.[0]); event.target.value = ""; }} />

      <AnimatePresence mode="wait">
        {step === "capture" && (
          <motion.section key="capture" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
            className="relative overflow-hidden rounded-3xl border bg-card p-6 md:p-10">
            <div className="pointer-events-none absolute -right-20 -top-20 size-72 rounded-full bg-indigo-500/15 blur-3xl" />
            <div className="pointer-events-none absolute -bottom-24 -left-16 size-72 rounded-full bg-rose-500/10 blur-3xl" />
            <div className="relative grid items-center gap-8 md:grid-cols-[1fr_auto]">
              <div>
                <div className="mb-4 inline-flex size-12 items-center justify-center rounded-2xl bg-indigo-500/15 text-brand">
                  <ScanFace className="size-6" />
                </div>
                <h3 className="text-xl font-semibold">What are you wearing today?</h3>
                <ul className="mt-3 space-y-1.5 text-sm text-muted-foreground">
                  <li className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-success" />Stand back so your whole outfit is in frame</li>
                  <li className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-success" />Good light helps us match colours</li>
                  <li className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-success" />You confirm every piece before anything is logged</li>
                </ul>
                <div className="mt-6 flex flex-col gap-2 sm:flex-row">
                  <Button size="lg" className="h-12" onClick={() => cameraRef.current?.click()}>
                    <Camera /> Take a photo
                  </Button>
                  <Button size="lg" variant="outline" className="h-12" onClick={() => libraryRef.current?.click()}>
                    <ImageUp /> Choose from library
                  </Button>
                </div>
              </div>
              <div aria-hidden className="mx-auto hidden h-56 w-40 rounded-[2rem] border-4 border-dashed border-muted-foreground/30 md:flex items-center justify-center">
                <ScanFace className="size-14 text-muted-foreground/40" />
              </div>
            </div>
          </motion.section>
        )}

        {step === "analyzing" && previewUrl && (
          <motion.section key="analyzing" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            className="mx-auto max-w-sm" aria-live="polite" aria-busy="true">
            <div className="relative overflow-hidden rounded-3xl border bg-muted">
              <img src={previewUrl} alt="Your outfit" className="aspect-[3/4] w-full object-cover" />
              <motion.div
                className="absolute inset-x-0 h-1 bg-indigo-400 shadow-[0_0_24px_6px_rgba(129,140,248,0.6)]"
                initial={{ top: "0%" }}
                animate={{ top: ["0%", "100%", "0%"] }}
                transition={{ duration: 2.4, repeat: Infinity, ease: "easeInOut" }}
              />
              <div className="absolute inset-x-0 bottom-0 flex items-center gap-2 bg-black/60 px-4 py-3 text-sm text-white">
                <Loader2 className="size-4 animate-spin" /> Matching against your wardrobe...
              </div>
            </div>
          </motion.section>
        )}

        {(step === "confirm" || step === "done") && log && (
          <motion.section key="confirm" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
            className="grid gap-6 md:grid-cols-[280px_minmax(0,1fr)]">
            <div className="space-y-3 md:sticky md:top-6 md:self-start">
              {(previewUrl || log.image_url) && (
                <img src={previewUrl || log.image_url || ""} alt="Your outfit" className="aspect-[3/4] w-full max-h-[60vh] rounded-3xl border object-cover" />
              )}
              {step === "confirm" && (
                <Button variant="ghost" size="sm" onClick={discard} className="w-full text-muted-foreground">
                  <X /> Discard and start over
                </Button>
              )}
            </div>

            {step === "done" ? (
              <div className="flex flex-col items-center justify-center rounded-3xl border bg-card p-8 text-center">
                <motion.div initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 260, damping: 18 }}>
                  <CheckCircle2 className="size-14 text-success" />
                </motion.div>
                <h3 className="mt-4 text-xl font-semibold">Outfit logged</h3>
                <p className="mt-1 text-sm text-muted-foreground">Wear counts and cost per wear are updated, and these pieces are in the wash.</p>
                <div className="mt-5 flex flex-wrap justify-center gap-2">
                  {log.confirmed_items.map((item) => (
                    <img loading="lazy" decoding="async" key={item.id} src={item.url} alt={getCategoryName(item.category)} className="size-16 rounded-xl bg-tile object-contain" />
                  ))}
                </div>
                <div className="mt-6 flex flex-wrap justify-center gap-2">
                  <Button onClick={reset}><Camera /> Log another</Button>
                  <Button variant="outline" asChild><Link to="/calendar">See wear history</Link></Button>
                  <Button variant="ghost" onClick={() => { undo(log); reset(); }}><Undo2 /> Undo</Button>
                </div>
              </div>
            ) : (
              <div className="min-w-0 space-y-5">
                <div className="flex items-start gap-2 rounded-2xl border border-indigo-500/30 bg-indigo-500/10 px-4 py-3 text-sm">
                  <Sparkles className="mt-0.5 size-4 shrink-0 text-brand" />
                  <span>
                    {anyCandidates
                      ? "We picked the closest matches. Tap to change anything, then confirm."
                      : "We couldn't find matching clothes. Add what you're wearing from your wardrobe."}
                  </span>
                </div>

                {log.regions.filter((region) => region.candidates.length > 0).map((region) => (
                  <div key={region.region}>
                    <div className="mb-2 flex items-center justify-between">
                      <h3 className="text-sm font-semibold">{region.label}</h3>
                      {region.candidates[0] && (
                        <span className="text-xs text-muted-foreground">best {Math.round(region.candidates[0].confidence * 100)}%</span>
                      )}
                    </div>
                    <div className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1">
                      {region.candidates.map((candidate) => (
                        <CandidateCard
                          key={candidate.item_id}
                          candidate={candidate}
                          selected={!!selected[candidate.item_id]}
                          onToggle={() => toggle({ id: candidate.item_id, url: candidate.url, category: candidate.category, name: candidate.name })}
                        />
                      ))}
                    </div>
                  </div>
                ))}

                <div className="rounded-2xl border bg-card p-4">
                  <div className="mb-3 flex items-center justify-between gap-3">
                    <h3 className="text-sm font-semibold">Logging {selectedList.length} {selectedList.length === 1 ? "piece" : "pieces"}</h3>
                    <Button variant="outline" size="sm" onClick={() => setPickerOpen(true)}>
                      <Plus /> Add from wardrobe
                    </Button>
                  </div>
                  {selectedList.length === 0 ? (
                    <p className="text-sm text-muted-foreground">Nothing selected yet.</p>
                  ) : (
                    <ul className="flex flex-wrap gap-2">
                      {selectedList.map((piece) => (
                        <li key={piece.id} className="flex items-center gap-2 rounded-full border bg-background py-1 pl-1 pr-2 text-xs">
                          <img loading="lazy" decoding="async" src={piece.url} alt="" className="size-7 rounded-full bg-tile object-contain" />
                          {piece.name || getCategoryName(piece.category)}
                          <button type="button" onClick={() => toggle(piece)} aria-label={`Remove ${piece.name || getCategoryName(piece.category)}`} className="text-muted-foreground hover:text-danger">
                            <X className="size-3.5" />
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}

                  <fieldset className="mt-4">
                    <legend className="mb-2 text-xs font-medium text-muted-foreground">Worn</legend>
                    <div className="flex flex-wrap items-center gap-2">
                      {(["today", "yesterday", "custom"] as const).map((value) => (
                        <button
                          key={value}
                          type="button"
                          aria-pressed={when === value}
                          onClick={() => setWhen(value)}
                          className={cn(
                            "rounded-full border px-3 py-1 text-xs font-medium capitalize transition-colors",
                            when === value ? "border-indigo-400 bg-indigo-500/15 text-brand-soft" : "text-muted-foreground hover:text-foreground"
                          )}
                        >
                          {value === "custom" ? "Pick a date" : value}
                        </button>
                      ))}
                      {when === "custom" && (
                        <>
                          <Label htmlFor="worn-date" className="sr-only">Date worn</Label>
                          <Input id="worn-date" type="date" value={customDate} max={localDateInput(new Date())}
                            onChange={(event) => setCustomDate(event.target.value)} className="h-8 w-auto" />
                        </>
                      )}
                    </div>
                  </fieldset>

                  <Button size="lg" className="mt-5 h-12 w-full" disabled={saving || selectedList.length === 0 || (when === "custom" && !customDate)} onClick={confirm}>
                    {saving ? <Loader2 className="animate-spin" /> : <Check />} Log this outfit
                  </Button>
                </div>
              </div>
            )}
          </motion.section>
        )}
      </AnimatePresence>

      <section aria-labelledby="recent-heading" className="mt-10">
        <h3 id="recent-heading" className="mb-3 text-lg font-semibold">Recently logged</h3>
        {recent === null ? (
          <div aria-busy="true" aria-label="Loading" className="flex gap-3">
            {Array.from({ length: 4 }, (_, index) => <div key={index} className="h-40 w-28 skeleton rounded-2xl" />)}
          </div>
        ) : recent.length === 0 ? (
          <EmptyState icon={ScanFace} title="No selfies logged yet" description="Your logged outfits show up here and in your wear history." />
        ) : (
          <div className="-mx-1 flex gap-3 overflow-x-auto px-1 pb-2">
            {recent.map((entry) => (
              <div key={entry.id} className="w-32 shrink-0 overflow-hidden rounded-2xl border bg-card">
                {entry.image_url ? (
                  <img src={entry.image_url} alt="Logged outfit" loading="lazy" className="aspect-[3/4] w-full object-cover" />
                ) : (
                  <div className="grid aspect-[3/4] grid-cols-2 gap-0.5 bg-tile p-0.5">
                    {entry.confirmed_items.slice(0, 4).map((item) => (
                      <img loading="lazy" decoding="async" key={item.id} src={item.url} alt="" className="h-full w-full object-contain" />
                    ))}
                  </div>
                )}
                <div className="flex items-center justify-between gap-1 px-2 py-1.5">
                  <span className="text-[11px] text-muted-foreground">
                    {new Date(entry.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                  </span>
                  <Badge variant="secondary" className="text-[10px]">{entry.confirmed_item_ids.length} pcs</Badge>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <Dialog open={pickerOpen} onOpenChange={setPickerOpen}>
        <DialogContent side="bottom" className="md:left-1/2 md:right-auto md:top-1/2 md:bottom-auto md:w-[calc(100%-2rem)] md:max-w-2xl md:-translate-x-1/2 md:-translate-y-1/2 md:rounded-2xl">
          <DialogHeader>
            <DialogTitle>Add from your wardrobe</DialogTitle>
            <DialogDescription>Tap everything you're wearing.</DialogDescription>
          </DialogHeader>
          <WardrobePicker
            selected={selectedList.map((piece) => piece.id)}
            onToggle={(item: PickerItem) => toggle({ id: item.id, url: item.image_url, category: item.category, name: item.name })}
          />
          <DialogFooter>
            <Button onClick={() => setPickerOpen(false)}>Done ({selectedList.length})</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

    </div>
  );
}
