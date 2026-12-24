import OutfitCollage from "@/components/social/OutfitCollage";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EmptyState, SkeletonGrid } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import type { LookbookEntry, SavedOutfitSummary } from "@/lib/social/types";
import { ArrowDown, ArrowUp, BookImage, Check, Loader2, Pencil, Plus, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

const CAPTION_MAX = 280;

function CaptionEditor({ entry, onSave }: { entry: LookbookEntry; onSave: (caption: string) => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(entry.caption ?? "");
  const [saving, setSaving] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    try {
      await onSave(value);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  if (!editing) {
    return (
      <button
        type="button"
        onClick={() => { setValue(entry.caption ?? ""); setEditing(true); }}
        className="group flex w-full items-start gap-2 text-left text-sm"
        aria-label={`Edit caption for ${entry.name}`}
      >
        <span className={`grow ${entry.caption ? "" : "text-muted-foreground italic"}`}>{entry.caption || "Add a caption"}</span>
        <Pencil className="mt-0.5 size-3.5 shrink-0 text-muted-foreground opacity-60 group-hover:opacity-100" />
      </button>
    );
  }

  return (
    <form onSubmit={submit} className="flex items-center gap-1">
      <Input
        autoFocus
        value={value}
        maxLength={CAPTION_MAX}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => { if (event.key === "Escape") setEditing(false); }}
        aria-label="Caption"
        className="h-8"
      />
      <Button type="submit" size="icon-sm" disabled={saving} aria-label="Save caption">
        {saving ? <Loader2 className="animate-spin" /> : <Check />}
      </Button>
      <Button type="button" size="icon-sm" variant="ghost" onClick={() => setEditing(false)} aria-label="Cancel editing">
        <X />
      </Button>
    </form>
  );
}

function AddOutfitDialog({ open, onOpenChange, existing, onAdded }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  existing: Set<number>;
  onAdded: () => void;
}) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [outfits, setOutfits] = useState<SavedOutfitSummary[] | null>(null);
  const [error, setError] = useState("");
  const [chosen, setChosen] = useState<number | null>(null);
  const [caption, setCaption] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    apiJson<{ results: SavedOutfitSummary[] }>("/wardrobe/saved-outfits")
      .then((data) => { if (!cancelled) { setOutfits(data.results); setError(""); } })
      .catch((err) => { if (!cancelled) setError(errorMessage(err, "Couldn't load your saved outfits.")); });
    return () => { cancelled = true; };
  }, [apiJson, open]);

  const available = (outfits ?? []).filter((outfit) => !existing.has(outfit.id));

  const close = (value: boolean) => {
    onOpenChange(value);
    if (!value) { setChosen(null); setCaption(""); }
  };

  const submit = async () => {
    if (chosen === null) return;
    setSaving(true);
    try {
      await apiJson("/social/lookbook", "POST", { saved_outfit_id: chosen, caption: caption.trim() || null });
      showToast("Added to your lookbook");
      close(false);
      onAdded();
    } catch (err) {
      showToast(errorMessage(err, "Couldn't add that outfit."), { isError: true });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Add an outfit</DialogTitle>
          <DialogDescription>Choose one of your saved outfits. Only its photos appear on your public page.</DialogDescription>
        </DialogHeader>

        {error && <p className="text-sm text-danger">{error}</p>}
        {!error && outfits === null && (
          <div aria-busy="true" className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {Array.from({ length: 6 }, (_, index) => <div key={index} className="aspect-square rounded-xl skeleton" />)}
          </div>
        )}
        {outfits !== null && available.length === 0 && (
          <EmptyState
            icon={BookImage}
            title={outfits.length === 0 ? "No saved outfits yet" : "Every saved outfit is already here"}
            description="Save outfits you love from Outfit Ideas, then add them to your lookbook."
          >
            <Button asChild size="sm"><Link to="/outfits">Find outfits</Link></Button>
          </EmptyState>
        )}
        {available.length > 0 && (
          <div role="radiogroup" aria-label="Saved outfits" className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {available.map((outfit) => {
              const active = chosen === outfit.id;
              return (
                <button
                  key={outfit.id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => setChosen(outfit.id)}
                  className={`overflow-hidden rounded-xl border bg-background text-left ring-2 transition ${active ? "ring-indigo-400" : "ring-transparent hover:ring-border"}`}
                >
                  <OutfitCollage items={outfit.items} />
                  <p className="truncate px-2 pb-2 text-xs font-medium">{outfit.name}</p>
                </button>
              );
            })}
          </div>
        )}

        {chosen !== null && (
          <div className="mt-4 space-y-2">
            <Label htmlFor="lookbook-new-caption">Caption (optional)</Label>
            <Input id="lookbook-new-caption" value={caption} maxLength={CAPTION_MAX} onChange={(event) => setCaption(event.target.value)}
              placeholder="Sunday brunch, rainy commute..." />
          </div>
        )}

        <DialogFooter>
          <Button variant="ghost" onClick={() => close(false)}>Cancel</Button>
          <Button disabled={chosen === null || saving} onClick={submit}>
            {saving && <Loader2 className="animate-spin" />} Add to lookbook
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function LookbookEntries() {
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();
  const [entries, setEntries] = useState<LookbookEntry[] | null>(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);

  const load = useCallback(() => {
    apiJson<{ results: LookbookEntry[] }>("/social/lookbook")
      .then((data) => { setEntries(data.results); setError(""); })
      .catch((err) => setError(errorMessage(err, "Couldn't load your lookbook.")));
  }, [apiJson]);

  useEffect(() => {
    if (isReady) load();
  }, [isReady, load]);

  const move = async (index: number, delta: number) => {
    if (!entries) return;
    const target = index + delta;
    if (target < 0 || target >= entries.length) return;
    const previous = entries;
    const next = [...entries];
    [next[index], next[target]] = [next[target], next[index]];
    setEntries(next);
    try {
      await apiJson("/social/lookbook/order", "PUT", { entry_ids: next.map((entry) => entry.id) });
    } catch (err) {
      setEntries(previous);
      showToast(errorMessage(err, "Couldn't reorder your lookbook."), { isError: true });
    }
  };

  const remove = async (entry: LookbookEntry) => {
    if (!entries) return;
    const previous = entries;
    setEntries(entries.filter((value) => value.id !== entry.id));
    try {
      await apiJson(`/social/lookbook/${entry.id}`, "DELETE");
      showToast(`Removed "${entry.name}" from your lookbook`);
    } catch (err) {
      setEntries(previous);
      showToast(errorMessage(err, "Couldn't remove that outfit."), { isError: true });
    }
  };

  const saveCaption = async (entry: LookbookEntry, caption: string) => {
    try {
      const saved = await apiJson<{ caption: string | null }>(`/social/lookbook/${entry.id}`, "PATCH", { caption: caption.trim() || null });
      setEntries((current) => current?.map((value) => value.id === entry.id ? { ...value, caption: saved.caption } : value) ?? current);
    } catch (err) {
      showToast(errorMessage(err, "Couldn't save the caption."), { isError: true });
      throw err;
    }
  };

  if (error) {
    return (
      <EmptyState icon={BookImage} title="Couldn't load your lookbook" description={error}>
        <Button size="sm" variant="secondary" onClick={load}>Try again</Button>
      </EmptyState>
    );
  }
  if (!entries) return <SkeletonGrid count={6} />;

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          {entries.length === 0 ? "Pick the outfits you want to show off." : `${entries.length} outfit${entries.length === 1 ? "" : "s"}, shown in this order.`}
        </p>
        <Button size="sm" onClick={() => setAdding(true)}><Plus /> Add outfit</Button>
      </div>

      {entries.length === 0 ? (
        <EmptyState icon={BookImage} title="Your lookbook is empty" description="Add saved outfits to build a page you can share. Save outfits from Outfit Ideas first.">
          <div className="flex flex-wrap justify-center gap-2">
            <Button size="sm" onClick={() => setAdding(true)}><Plus /> Add outfit</Button>
            <Button size="sm" variant="secondary" asChild><Link to="/outfits">Find outfits</Link></Button>
          </div>
        </EmptyState>
      ) : (
        <ol className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4 pb-8">
          {entries.map((entry, index) => (
            <li key={entry.id} className="flex flex-col overflow-hidden rounded-2xl border bg-card">
              <div className="flex items-center justify-between gap-2 px-4 py-3">
                <span className="truncate text-sm font-semibold">{entry.name}</span>
                <span className="text-xs text-muted-foreground">#{index + 1}</span>
              </div>
              <OutfitCollage items={entry.items} showLabels />
              <div className="px-4 pt-3">
                <CaptionEditor entry={entry} onSave={(caption) => saveCaption(entry, caption)} />
              </div>
              <div className="mt-auto flex items-center gap-1 p-3">
                <Button size="icon-sm" variant="ghost" disabled={index === 0} onClick={() => move(index, -1)} aria-label={`Move ${entry.name} up`}>
                  <ArrowUp />
                </Button>
                <Button size="icon-sm" variant="ghost" disabled={index === entries.length - 1} onClick={() => move(index, 1)} aria-label={`Move ${entry.name} down`}>
                  <ArrowDown />
                </Button>
                <Button size="sm" variant="ghost" className="ml-auto text-danger hover:text-danger" onClick={() => remove(entry)} aria-label={`Remove ${entry.name} from lookbook`}>
                  <Trash2 /> Remove
                </Button>
              </div>
            </li>
          ))}
        </ol>
      )}

      <AddOutfitDialog open={adding} onOpenChange={setAdding} existing={new Set(entries.map((entry) => entry.saved_outfit_id))} onAdded={load} />
    </div>
  );
}
