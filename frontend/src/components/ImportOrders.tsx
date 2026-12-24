import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DemoBadge, FeatureDemoBadge } from "@/components/ui/feature-states";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/native-select";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { ApiError, errorMessage } from "@/lib/apiError";
import { CATEGORY_GROUPS } from "@/lib/categories";
import { featureMode, useFeatures } from "@/lib/features";
import { cn } from "@/lib/utils";
import {
  CheckCircle2, ClipboardPaste, Copy, ImageUp, Inbox, Loader2, Mail, Plus, ReceiptText, RefreshCw, Shirt, Trash2, Wand2, X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { ConfirmResult, ImportBatch, ImportCandidate } from "./assistant/types";

type Tab = "paste" | "screenshot" | "forward";
type Draft = Pick<ImportCandidate, "id" | "name" | "category" | "color" | "brand" | "price" | "currency" | "image_url" | "selected">;

const MAX_IMAGE_BYTES = 8 * 1024 * 1024;
const SAMPLE_EMAIL = `From: Northwind Apparel <orders@northwind-apparel.example>
Subject: Your order #NW-20481 is confirmed

Thanks for shopping with Northwind Apparel!

Organic cotton crew tee
Colour: Sage
Size: M  Qty: 1
$24.00

Slim fit chinos
Colour: Navy
Size: 32  Qty: 1
$58.00

Suede chelsea boots
Colour: Tan
$135.00

Subtotal: $217.00
Shipping: $0.00
Total: $217.00`;

const TABS: { id: Tab; label: string; icon: typeof Mail }[] = [
  { id: "paste", label: "Paste email", icon: ClipboardPaste },
  { id: "screenshot", label: "Screenshot", icon: ImageUp },
  { id: "forward", label: "Forward", icon: Mail },
];

const SOURCE_LABELS: Record<ImportBatch["source"], string> = {
  email_text: "Pasted email",
  screenshot: "Screenshot",
  forward: "Forwarded email",
};

const toDraft = (candidate: ImportCandidate): Draft => ({
  id: candidate.id, name: candidate.name, category: candidate.category, color: candidate.color, brand: candidate.brand,
  price: candidate.price, currency: candidate.currency, image_url: candidate.image_url, selected: candidate.selected,
});

const readAsDataUrl = (file: File) => new Promise<string>((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result));
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(file);
});

const formatPrice = (price: number | null, currency: string | null) => {
  if (price === null) return null;
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency: currency || "USD" }).format(price);
  } catch {
    return `${price.toFixed(2)} ${currency ?? ""}`.trim();
  }
};

export default function ImportOrders() {
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const { data: features } = useFeatures();
  const isDemo = featureMode(features, "order_import") === "demo";
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedBatch = searchParams.get("batch");

  const [tab, setTab] = useState<Tab>("paste");
  const [emailText, setEmailText] = useState("");
  const [image, setImage] = useState<{ dataUrl: string; name: string; type: string } | null>(null);
  const [screenshotText, setScreenshotText] = useState("");
  const [dragging, setDragging] = useState(false);
  const [extracting, setExtracting] = useState(false);

  const [batch, setBatch] = useState<ImportBatch | null>(null);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [showErrors, setShowErrors] = useState(false);
  const [result, setResult] = useState<ConfirmResult | null>(null);
  const [recent, setRecent] = useState<ImportBatch[] | null>(null);
  const [forwarding, setForwarding] = useState<{ address: string; mode: string } | null>(null);
  const [forwardBusy, setForwardBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const reviewRef = useRef<HTMLDivElement>(null);

  const openBatch = (next: ImportBatch) => {
    setBatch(next);
    setDrafts(next.candidates.map(toDraft));
    setShowErrors(false);
    setResult(null);
    setTimeout(() => reviewRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
  };

  const rememberBatch = (next: ImportBatch) => {
    setRecent((current) => [next, ...(current ?? []).filter((item) => item.id !== next.id)]);
  };

  useEffect(() => {
    if (!isReady) return;
    let cancelled = false;
    apiJson<{ results: ImportBatch[] }>("/assistant/imports")
      .then((data) => !cancelled && setRecent(data.results))
      .catch((error) => {
        console.error(error);
        if (!cancelled) setRecent([]);
      });
    return () => { cancelled = true; };
  }, [apiJson, isReady]);

  // /import?batch=ID, e.g. from the inbox notification for a forwarded email
  useEffect(() => {
    if (!isReady || !requestedBatch) return;
    let cancelled = false;
    apiJson<ImportBatch>(`/assistant/imports/${requestedBatch}`)
      .then((data) => {
        if (cancelled) return;
        if (data.status === "review") openBatch(data);
        setSearchParams({}, { replace: true });
      })
      .catch(() => {
        if (!cancelled) showToast("That import couldn't be found.", { isError: true });
      });
    return () => { cancelled = true; };
    // openBatch only sets state, so it doesn't need to re-run the request
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiJson, isReady, requestedBatch]);

  const loadForwarding = async (rotate = false) => {
    setForwardBusy(true);
    try {
      setForwarding(await apiJson(rotate ? "/assistant/forwarding-address/rotate" : "/assistant/forwarding-address", rotate ? "POST" : "GET"));
      if (rotate) showToast("New address created. The old one no longer works.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't load your forwarding address."), { isError: true });
    } finally {
      setForwardBusy(false);
    }
  };

  const chooseTab = (next: Tab) => {
    setTab(next);
    if (next === "forward" && !forwarding && !forwardBusy) loadForwarding();
  };

  const handleExtracted = (next: ImportBatch) => {
    rememberBatch(next);
    if (!next.candidates.length) {
      showToast("No clothes found in that order. Check the text, or add the items by hand.", { isError: true });
    }
    openBatch(next);
  };

  const failExtraction = (error: unknown) => {
    if (!(error instanceof ApiError && error.upgrade)) {
      showToast(errorMessage(error, "Couldn't read that order. Please try again."), { isError: true });
    }
  };

  const extractText = async () => {
    if (!emailText.trim()) return;
    setExtracting(true);
    try {
      handleExtracted(await apiJson<ImportBatch>("/assistant/imports/text", "POST", { text: emailText }));
      setEmailText("");
    } catch (error) {
      failExtraction(error);
    } finally {
      setExtracting(false);
    }
  };

  const pickFile = async (file: File | undefined) => {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      showToast("Choose an image file (PNG, JPEG, WebP or GIF).", { isError: true });
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      showToast("That screenshot is over 8 MB. Try a smaller one.", { isError: true });
      return;
    }
    try {
      setImage({ dataUrl: await readAsDataUrl(file), name: file.name, type: file.type });
    } catch {
      showToast("Couldn't read that file.", { isError: true });
    }
  };

  const extractScreenshot = async () => {
    if (!image) return;
    setExtracting(true);
    try {
      handleExtracted(await apiJson<ImportBatch>("/assistant/imports/screenshot", "POST", {
        image: image.dataUrl, media_type: image.type, text: screenshotText.trim() || null,
      }));
      setImage(null);
      setScreenshotText("");
    } catch (error) {
      failExtraction(error);
    } finally {
      setExtracting(false);
    }
  };

  const sendDemoEmail = async () => {
    setForwardBusy(true);
    try {
      handleExtracted(await apiJson<ImportBatch>("/assistant/forwarding-address/demo", "POST"));
      showToast("A sample order arrived at your forwarding address.");
    } catch (error) {
      failExtraction(error);
    } finally {
      setForwardBusy(false);
    }
  };

  const copyAddress = async () => {
    if (!forwarding) return;
    try {
      await navigator.clipboard.writeText(forwarding.address);
      showToast("Address copied.");
    } catch {
      showToast("Couldn't copy. Select the address and copy it instead.", { isError: true });
    }
  };

  const updateDraft = (id: number, changes: Partial<Draft>) => {
    setDrafts((current) => current.map((draft) => (draft.id === id ? { ...draft, ...changes } : draft)));
  };

  const addRow = async () => {
    if (!batch) return;
    try {
      const candidate = await apiJson<ImportCandidate>(`/assistant/imports/${batch.id}/candidates`, "POST", { name: "New item" });
      setDrafts((current) => [...current, toDraft(candidate)]);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't add a row."), { isError: true });
    }
  };

  const removeRow = async (id: number) => {
    if (!batch) return;
    const before = drafts;
    setDrafts((current) => current.filter((draft) => draft.id !== id));
    try {
      await apiJson(`/assistant/imports/${batch.id}/candidates/${id}`, "DELETE");
    } catch (error) {
      setDrafts(before);
      showToast(errorMessage(error, "Couldn't remove that item."), { isError: true });
    }
  };

  const selected = drafts.filter((draft) => draft.selected);
  const invalidIds = useMemo(
    () => new Set(drafts.filter((draft) => draft.selected && (!draft.name.trim() || draft.category === null)).map((draft) => draft.id)),
    [drafts],
  );

  const confirm = async () => {
    if (!batch) return;
    if (invalidIds.size) {
      setShowErrors(true);
      showToast("Give every ticked item a name and a category.", { isError: true });
      return;
    }
    setConfirming(true);
    try {
      const edits = drafts.map((draft) => ({
        id: draft.id,
        selected: draft.selected,
        category: draft.category,
        color: draft.color?.trim() || null,
        brand: draft.brand?.trim() || null,
        price: draft.price,
        currency: draft.currency?.trim().toUpperCase().slice(0, 3) || null,
        ...(draft.name.trim() && { name: draft.name.trim() }),
      }));
      const confirmed = await apiJson<ConfirmResult>(`/assistant/imports/${batch.id}/confirm`, "POST", { candidates: edits });
      setResult(confirmed);
      setBatch(null);
      rememberBatch(confirmed.batch);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't add these items. Please try again."), { isError: true });
    } finally {
      setConfirming(false);
    }
  };

  const discard = async () => {
    if (!batch) return;
    try {
      rememberBatch(await apiJson<ImportBatch>(`/assistant/imports/${batch.id}/discard`, "POST"));
      setBatch(null);
      showToast("Import discarded.");
    } catch (error) {
      showToast(errorMessage(error, "Couldn't discard this import."), { isError: true });
    }
  };

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    pickFile(event.dataTransfer.files?.[0]);
  };

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Import orders" description="Add clothes straight from an order confirmation: paste it, snap it or forward it.">
        <FeatureDemoBadge feature="order_import" />
      </PageHeader>

      <div className="rounded-2xl border bg-card/60 backdrop-blur">
        <div role="tablist" aria-label="How to import" className="grid grid-cols-3 gap-1 border-b p-1.5">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              role="tab"
              id={`import-tab-${id}`}
              aria-selected={tab === id}
              aria-controls={`import-panel-${id}`}
              onClick={() => chooseTab(id)}
              className={cn(
                "flex items-center justify-center gap-2 rounded-xl px-2 py-2 text-sm font-medium transition-colors",
                tab === id ? "bg-accent text-foreground" : "text-muted-foreground hover:text-foreground",
              )}
            >
              <Icon className="size-4" aria-hidden /> <span className="truncate">{label}</span>
            </button>
          ))}
        </div>

        <div className="p-4 sm:p-6" role="tabpanel" id={`import-panel-${tab}`} aria-labelledby={`import-tab-${tab}`}>
          {tab === "paste" && (
            <div className="space-y-3">
              <div className="flex items-end justify-between gap-2">
                <label htmlFor="order-text" className="text-sm font-medium">Order confirmation email</label>
                <button type="button" onClick={() => setEmailText(SAMPLE_EMAIL)} className="text-xs text-brand hover:text-brand-soft">
                  Try a sample
                </button>
              </div>
              <Textarea
                id="order-text"
                value={emailText}
                onChange={(event) => setEmailText(event.target.value)}
                placeholder="Open the email from the store, select everything, and paste it here."
                className="min-h-48 font-mono text-xs md:text-xs"
                maxLength={20000}
              />
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="text-xs text-muted-foreground">Shipping, taxes and totals are skipped automatically.</p>
                <Button onClick={extractText} disabled={!emailText.trim() || extracting}>
                  {extracting ? <Loader2 className="animate-spin" /> : <Wand2 />} Find items
                </Button>
              </div>
            </div>
          )}

          {tab === "screenshot" && (
            <div className="space-y-3">
              {isDemo && (
                <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-warning">
                  Demo mode can't read images yet, so a screenshot returns sample items. Paste any text from the
                  page below and it will be read for real.
                </p>
              )}
              {image ? (
                <div className="relative overflow-hidden rounded-xl border bg-background/50">
                  <img src={image.dataUrl} alt="Order screenshot preview" className="mx-auto max-h-80 object-contain" />
                  <Button size="icon-sm" variant="secondary" className="absolute right-2 top-2" aria-label="Remove screenshot" onClick={() => setImage(null)}>
                    <X />
                  </Button>
                  <p className="truncate border-t px-3 py-2 text-xs text-muted-foreground">{image.name}</p>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => fileInput.current?.click()}
                  onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={onDrop}
                  className={cn(
                    "flex w-full flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-12 text-center transition-colors",
                    dragging ? "border-indigo-400 bg-indigo-500/10" : "hover:border-indigo-400/50 hover:bg-accent/30",
                  )}
                >
                  <ImageUp className="mb-3 size-8 text-muted-foreground" aria-hidden />
                  <span className="font-medium">Drop a screenshot of your order</span>
                  <span className="mt-1 text-xs text-muted-foreground">or tap to choose one · PNG, JPEG, WebP · up to 8 MB</span>
                </button>
              )}
              <input ref={fileInput} type="file" accept="image/png,image/jpeg,image/webp,image/gif" className="sr-only"
                aria-label="Choose an order screenshot"
                onChange={(event: ChangeEvent<HTMLInputElement>) => { pickFile(event.target.files?.[0]); event.target.value = ""; }} />
              <label htmlFor="screenshot-text" className="block text-sm font-medium">
                Text from the page <span className="font-normal text-muted-foreground">(optional)</span>
              </label>
              <Textarea id="screenshot-text" value={screenshotText} onChange={(event) => setScreenshotText(event.target.value)}
                placeholder="Anything you can copy from the order page helps." className="min-h-20" maxLength={20000} />
              <div className="flex justify-end">
                <Button onClick={extractScreenshot} disabled={!image || extracting}>
                  {extracting ? <Loader2 className="animate-spin" /> : <Wand2 />} Read screenshot
                </Button>
              </div>
            </div>
          )}

          {tab === "forward" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm">Forward order emails to your private address and they'll wait here for review.</p>
                <DemoBadge title="Emails aren't really received in demo mode. Use the sample button to see how it works." />
              </div>
              <div className="flex flex-col gap-2 sm:flex-row">
                <div className="flex min-w-0 flex-1 items-center gap-2 rounded-xl border bg-background/60 px-3 py-2">
                  <Mail className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  {forwarding ? (
                    <code className="truncate text-sm" title={forwarding.address}>{forwarding.address}</code>
                  ) : (
                    <span className="h-4 w-56 skeleton rounded" aria-label="Loading address" />
                  )}
                </div>
                <div className="flex gap-2">
                  <Button variant="outline" onClick={copyAddress} disabled={!forwarding}><Copy /> Copy</Button>
                  <Button variant="ghost" onClick={() => loadForwarding(true)} disabled={forwardBusy} aria-label="Create a new address">
                    <RefreshCw className={cn(forwardBusy && "animate-spin")} />
                  </Button>
                </div>
              </div>
              <p className="text-xs text-muted-foreground">
                Keep this address private: anyone who has it can send orders into your review list. Make a new one any time.
              </p>
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-dashed p-4">
                <div>
                  <p className="text-sm font-medium">See it in action</p>
                  <p className="text-xs text-muted-foreground">Pretend a store just emailed a confirmation to that address.</p>
                </div>
                <Button onClick={sendDemoEmail} disabled={forwardBusy}>
                  {forwardBusy ? <Loader2 className="animate-spin" /> : <Inbox />} Send a sample email
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>

      <div ref={reviewRef} className="scroll-mt-6">
        {result && (
          <div className="mt-6 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-5">
            <div className="flex items-start gap-3">
              <CheckCircle2 className="mt-0.5 size-6 shrink-0 text-success" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="font-semibold">
                  Added {result.created} item{result.created === 1 ? "" : "s"} to your wardrobe
                </p>
                {result.created > result.with_embedding && (
                  <p className="mt-1 text-sm text-muted-foreground">
                    {result.created - result.with_embedding} came without a usable photo, so they won't appear in outfit
                    suggestions until you add one.
                  </p>
                )}
                <ul className="mt-3 flex gap-2 overflow-x-auto pb-1">
                  {result.items.map((item) => (
                    <li key={item.id} className="w-20 shrink-0">
                      <div className="aspect-square overflow-hidden rounded-lg bg-tile">
                        <img src={item.url} alt={item.name} loading="lazy" className="size-full object-contain" />
                      </div>
                      <p className="mt-1 truncate text-[11px]" title={item.name}>{item.name}</p>
                    </li>
                  ))}
                </ul>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button size="sm" asChild><Link to="/wardrobe">View wardrobe</Link></Button>
                  <Button size="sm" variant="ghost" onClick={() => setResult(null)}>Import another</Button>
                </div>
              </div>
            </div>
          </div>
        )}

        {batch && (
          <section className="mt-6 rounded-2xl border bg-card/60 backdrop-blur" aria-labelledby="review-heading">
            <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3 sm:px-6">
              <div className="min-w-0 flex-1">
                <h3 id="review-heading" className="font-semibold">Review {batch.store ? `your ${batch.store} order` : "your order"}</h3>
                <p className="text-xs text-muted-foreground">
                  Untick anything that isn't clothing, fix names and categories, then add them.
                </p>
              </div>
              {batch.demo && <DemoBadge label="Sample items" title="Demo mode can't read images, so these are examples." />}
              <Badge variant="outline">{batch.extracted_by === "llm" ? "Read by language model" : "Read by pattern matching"}</Badge>
            </div>

            {drafts.length === 0 ? (
              <div className="p-6">
                <EmptyState icon={ReceiptText} title="Nothing found" description="Add the items yourself, or try pasting the full email.">
                  <Button onClick={addRow}><Plus /> Add an item</Button>
                </EmptyState>
              </div>
            ) : (
              <ul className="divide-y">
                {drafts.map((draft) => {
                  const invalid = showErrors && invalidIds.has(draft.id);
                  const price = formatPrice(draft.price, draft.currency);
                  return (
                    <li key={draft.id} className={cn("flex gap-3 px-4 py-4 sm:px-6", !draft.selected && "opacity-60")}>
                      <input
                        type="checkbox"
                        checked={draft.selected}
                        onChange={(event) => updateDraft(draft.id, { selected: event.target.checked })}
                        aria-label={`Add ${draft.name || "this item"}`}
                        className="mt-3 size-4 shrink-0 accent-indigo-500"
                      />
                      <div className="size-16 shrink-0 overflow-hidden rounded-lg bg-tile sm:size-20">
                        {draft.image_url ? (
                          <img src={draft.image_url} alt="" loading="lazy" className="size-full object-contain" />
                        ) : (
                          <div className="flex size-full items-center justify-center text-zinc-500"><Shirt className="size-7" aria-hidden /></div>
                        )}
                      </div>
                      <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-6">
                        <Input
                          aria-label="Item name"
                          value={draft.name}
                          maxLength={120}
                          onChange={(event) => updateDraft(draft.id, { name: event.target.value })}
                          aria-invalid={invalid && !draft.name.trim()}
                          className="sm:col-span-6"
                        />
                        <NativeSelect
                          aria-label="Category"
                          value={draft.category ?? ""}
                          onChange={(event) => updateDraft(draft.id, {
                            category: event.target.value === "" ? null : Number(event.target.value),
                            ...(event.target.value !== "" && { selected: true }),
                          })}
                          aria-invalid={invalid && draft.category === null}
                          className={cn("sm:col-span-3", invalid && draft.category === null && "border-destructive")}
                        >
                          <option value="">Choose a category…</option>
                          {CATEGORY_GROUPS.map((group) => (
                            <optgroup key={group.slot} label={group.label}>
                              {group.options.map((option) => <option key={option.value} value={option.value}>{option.name}</option>)}
                            </optgroup>
                          ))}
                        </NativeSelect>
                        <Input
                          aria-label="Colour"
                          placeholder="Colour"
                          value={draft.color ?? ""}
                          maxLength={40}
                          onChange={(event) => updateDraft(draft.id, { color: event.target.value })}
                          className="sm:col-span-1"
                        />
                        <div className="flex gap-2 sm:col-span-2">
                          <Input
                            aria-label="Price"
                            placeholder="Price"
                            type="number"
                            inputMode="decimal"
                            min={0}
                            step="0.01"
                            value={draft.price ?? ""}
                            onChange={(event) => updateDraft(draft.id, { price: event.target.value === "" ? null : Number(event.target.value) })}
                          />
                          <Input
                            aria-label="Currency"
                            placeholder="USD"
                            value={draft.currency ?? ""}
                            maxLength={3}
                            onChange={(event) => updateDraft(draft.id, { currency: event.target.value.toUpperCase() })}
                            className="w-16 shrink-0 uppercase"
                          />
                        </div>
                        {invalid && (
                          <p className="text-xs text-danger sm:col-span-6">
                            {!draft.name.trim() ? "Add a name." : "Choose a category so it lands in the right part of your wardrobe."}
                          </p>
                        )}
                        {!invalid && price && !draft.selected && (
                          <p className="text-xs text-muted-foreground sm:col-span-6">{price} · not added</p>
                        )}
                      </div>
                      <Button size="icon-sm" variant="ghost" aria-label={`Remove ${draft.name || "item"}`} onClick={() => removeRow(draft.id)}>
                        <Trash2 />
                      </Button>
                    </li>
                  );
                })}
              </ul>
            )}

            <div className="flex flex-col-reverse gap-2 border-t px-4 py-3 sm:flex-row sm:items-center sm:px-6">
              <div className="flex gap-2">
                <Button variant="ghost" onClick={addRow}><Plus /> Add item</Button>
                <Button variant="ghost" onClick={discard}>Discard</Button>
              </div>
              <div className="sm:ml-auto">
                <Button onClick={confirm} disabled={confirming || selected.length === 0} className="w-full sm:w-auto">
                  {confirming ? <Loader2 className="animate-spin" /> : <CheckCircle2 />}
                  Add {selected.length} item{selected.length === 1 ? "" : "s"} to wardrobe
                </Button>
              </div>
            </div>
          </section>
        )}
      </div>

      <section className="mt-8" aria-labelledby="recent-heading">
        <h3 id="recent-heading" className="mb-3 text-sm font-semibold text-muted-foreground">Recent imports</h3>
        {recent === null ? (
          <div className="space-y-2" aria-busy="true" aria-label="Loading imports">
            {[0, 1].map((index) => <div key={index} className="h-14 skeleton rounded-xl" />)}
          </div>
        ) : recent.length === 0 ? (
          <p className="rounded-xl border border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
            Orders you import will be listed here.
          </p>
        ) : (
          <ul className="space-y-2">
            {recent.map((item) => (
              <li key={item.id} className="flex items-center gap-3 rounded-xl border bg-card/60 px-4 py-3">
                <ReceiptText className="size-5 shrink-0 text-muted-foreground" aria-hidden />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{item.store ?? "Unknown store"}</p>
                  <p className="truncate text-xs text-muted-foreground">
                    {SOURCE_LABELS[item.source]} · {item.candidates.length} item{item.candidates.length === 1 ? "" : "s"} ·{" "}
                    {new Date(item.created_at).toLocaleDateString([], { month: "short", day: "numeric" })}
                  </p>
                </div>
                {item.status === "review" ? (
                  <Button size="sm" variant="outline" onClick={() => openBatch(item)} disabled={batch?.id === item.id}>Review</Button>
                ) : (
                  <Badge variant={item.status === "confirmed" ? "success" : "secondary"}>
                    {item.status === "confirmed" ? "Added" : "Discarded"}
                  </Badge>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
