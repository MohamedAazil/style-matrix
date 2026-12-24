import ItemPicker from "@/components/social/ItemPicker";
import OutfitCollage from "@/components/social/OutfitCollage";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import type { PollOwner, SavedOutfitSummary, SocialItem } from "@/lib/social/types";
import type { ClothingItem, ItemsResponse, OutfitSlot, Recommendation } from "@/types";
import { Bookmark, Loader2, Plus, Shirt, Sparkles, X } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";

const MAX_OPTIONS = 4;
const SLOT_ORDER: OutfitSlot[] = ["outer", "top", "bottom", "fullbody", "shoes", "accessory"];
const EXPIRY_CHOICES = [
  { hours: 6, label: "6 hours" },
  { hours: 24, label: "1 day" },
  { hours: 48, label: "2 days" },
  { hours: 72, label: "3 days" },
  { hours: 168, label: "1 week" },
];

interface DraftOption {
  key: string;
  label: string;
  item_ids: number[];
  items: SocialItem[];
  saved_outfit_id?: number;
}

type Source = "saved" | "suggest" | "items";

const signature = (ids: number[]) => [...ids].sort((a, b) => a - b).join("-");

export default function PollComposer({ open, onOpenChange, initialItemSets, onCreated }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialItemSets: number[][];
  onCreated: (poll: PollOwner) => void;
}) {
  const { apiJson, isReady } = useApi();
  const { showToast } = useToast();

  const [question, setQuestion] = useState("Which outfit should I wear?");
  const [hours, setHours] = useState(48);
  const [options, setOptions] = useState<DraftOption[]>([]);
  const [source, setSource] = useState<Source>("saved");
  const [saved, setSaved] = useState<SavedOutfitSummary[] | null>(null);
  const [wardrobe, setWardrobe] = useState<Map<number, ClothingItem>>(new Map());
  const [picked, setPicked] = useState<number[]>([]);
  const [prompt, setPrompt] = useState("");
  const [suggestions, setSuggestions] = useState<Recommendation[] | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [seeded, setSeeded] = useState(false);

  useEffect(() => {
    if (!open || !isReady) return;
    let cancelled = false;
    Promise.all([
      apiJson<{ results: SavedOutfitSummary[] }>("/wardrobe/saved-outfits"),
      apiJson<ItemsResponse>("/wardrobe/items?limit=100"),
    ])
      .then(([outfits, items]) => {
        if (cancelled) return;
        setSaved(outfits.results);
        setWardrobe(new Map(items.results.map((item) => [item.id, item])));
      })
      .catch((error) => {
        if (!cancelled) {
          setSaved([]);
          showToast(errorMessage(error, "Couldn't load your outfits."), { isError: true });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open, isReady, apiJson, showToast]);

  // Options passed in the link (?options=1-2-3,4-5-6), once the wardrobe is known
  useEffect(() => {
    if (seeded || !open || wardrobe.size === 0 || initialItemSets.length === 0) return;
    const drafts = initialItemSets
      .map((ids) => ids.filter((id) => wardrobe.has(id)))
      .filter((ids) => ids.length > 0)
      .slice(0, MAX_OPTIONS)
      .map((ids, index) => ({
        key: `link-${index}`,
        label: "",
        item_ids: ids,
        items: ids.map((id) => ({ url: wardrobe.get(id)!.image_url, category: wardrobe.get(id)!.category })),
      }));
    setOptions(drafts);
    setSeeded(true);
  }, [seeded, open, wardrobe, initialItemSets]);

  const taken = useMemo(() => new Set(options.map((option) => signature(option.item_ids))), [options]);
  const full = options.length >= MAX_OPTIONS;

  const addOption = (option: Omit<DraftOption, "key">) => {
    if (full) {
      showToast(`A poll can have up to ${MAX_OPTIONS} options.`, { isError: true });
      return;
    }
    if (taken.has(signature(option.item_ids))) {
      showToast("That outfit is already an option.", { isError: true });
      return;
    }
    setOptions((current) => [...current, { ...option, key: `${Date.now()}-${current.length}` }]);
  };

  const addPicked = () => {
    const items = picked.flatMap((id) => {
      const item = wardrobe.get(id);
      return item ? [{ url: item.image_url, category: item.category }] : [];
    });
    addOption({ label: "", item_ids: picked, items });
    setPicked([]);
  };

  const suggest = async (event: FormEvent) => {
    event.preventDefault();
    setSuggesting(true);
    try {
      const data = await apiJson<{ recommendations?: Recommendation[] }>("/recommendation/recommend", "POST", {
        prompt: prompt.trim() || "A great outfit for today",
      });
      setSuggestions(data.recommendations ?? []);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't get suggestions."), { isError: true });
    } finally {
      setSuggesting(false);
    }
  };

  const reset = () => {
    setQuestion("Which outfit should I wear?");
    setHours(48);
    setOptions([]);
    setPicked([]);
    setSuggestions(null);
    setPrompt("");
  };

  const submit = async () => {
    if (options.length < 2) return;
    setSubmitting(true);
    try {
      const poll = await apiJson<PollOwner>("/social/polls", "POST", {
        question: question.trim() || "Which outfit should I wear?",
        expires_in_hours: hours,
        options: options.map((option) => ({
          label: option.label.trim() || null,
          ...(option.saved_outfit_id ? { saved_outfit_id: option.saved_outfit_id } : { item_ids: option.item_ids }),
        })),
      });
      reset();
      onCreated(poll);
    } catch (error) {
      showToast(errorMessage(error, "Couldn't create the poll."), { isError: true });
    } finally {
      setSubmitting(false);
    }
  };

  const sourceTabs: { id: Source; label: string; icon: typeof Bookmark }[] = [
    { id: "saved", label: "Saved outfits", icon: Bookmark },
    { id: "suggest", label: "Suggestions", icon: Sparkles },
    { id: "items", label: "Pick clothes", icon: Shirt },
  ];

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent side="bottom" className="md:inset-x-auto md:left-1/2 md:bottom-auto md:top-1/2 md:w-[calc(100%-2rem)] md:max-w-3xl md:-translate-x-1/2 md:-translate-y-1/2 md:rounded-2xl md:max-h-[90vh]">
        <DialogHeader>
          <DialogTitle>Ask your friends</DialogTitle>
          <DialogDescription>Pick 2 to 4 outfits. Anyone with the link can vote, no sign-up needed. They only see the photos.</DialogDescription>
        </DialogHeader>

        <div className="grid gap-4 sm:grid-cols-[1fr_auto]">
          <div className="grid gap-1.5">
            <Label htmlFor="poll-question">Question</Label>
            <Input id="poll-question" value={question} maxLength={140} onChange={(event) => setQuestion(event.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="poll-expiry">Voting closes in</Label>
            <NativeSelect id="poll-expiry" value={hours} onChange={(event) => setHours(Number(event.target.value))}>
              {EXPIRY_CHOICES.map((choice) => <option key={choice.hours} value={choice.hours}>{choice.label}</option>)}
            </NativeSelect>
          </div>
        </div>

        <section aria-label="Poll options" className="mt-5">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-semibold">Options <span className="text-muted-foreground font-normal">({options.length}/{MAX_OPTIONS})</span></h3>
            {options.length < 2 && <span className="text-xs text-muted-foreground">Add at least 2</span>}
          </div>
          {options.length === 0 ? (
            <div className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">
              Add outfits from your saved looks, fresh suggestions, or pick clothes yourself.
            </div>
          ) : (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              {options.map((option, index) => (
                <div key={option.key} className="relative rounded-xl border bg-background/40 overflow-hidden">
                  <span className="absolute left-2 top-2 z-10 grid size-6 place-items-center rounded-full bg-indigo-500 text-xs font-bold text-white">
                    {String.fromCharCode(65 + index)}
                  </span>
                  <Button
                    type="button"
                    size="icon-xs"
                    variant="secondary"
                    className="absolute right-2 top-2 z-10"
                    aria-label={`Remove option ${String.fromCharCode(65 + index)}`}
                    onClick={() => setOptions((current) => current.filter((entry) => entry.key !== option.key))}
                  >
                    <X />
                  </Button>
                  <OutfitCollage items={option.items} />
                  <div className="p-2">
                    <Input
                      aria-label={`Label for option ${String.fromCharCode(65 + index)}`}
                      placeholder="Label (optional)"
                      value={option.label}
                      maxLength={60}
                      className="h-8 text-xs"
                      onChange={(event) => setOptions((current) => current.map((entry) =>
                        entry.key === option.key ? { ...entry, label: event.target.value } : entry))}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {!full && (
          <section aria-label="Add an option" className="mt-5 rounded-xl border p-3">
            <div role="tablist" className="mb-3 flex gap-1 overflow-x-auto">
              {sourceTabs.map((tab) => (
                <Button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={source === tab.id}
                  size="sm"
                  variant={source === tab.id ? "secondary" : "ghost"}
                  onClick={() => setSource(tab.id)}
                >
                  <tab.icon /> {tab.label}
                </Button>
              ))}
            </div>

            {source === "saved" && (
              saved === null ? (
                <div className="flex justify-center py-6"><Loader2 className="size-5 animate-spin text-muted-foreground" /></div>
              ) : saved.length === 0 ? (
                <p className="py-4 text-center text-sm text-muted-foreground">No saved outfits yet. Save some from Outfit Ideas, or try the other tabs.</p>
              ) : (
                <div className="grid grid-cols-3 sm:grid-cols-4 gap-2 max-h-72 overflow-y-auto pr-1">
                  {saved.map((outfit) => {
                    const ids = outfit.items.map((item) => item.id as number);
                    const used = taken.has(signature(ids));
                    return (
                      <button
                        key={outfit.id}
                        type="button"
                        disabled={used}
                        onClick={() => addOption({ label: outfit.name, item_ids: ids, items: outfit.items, saved_outfit_id: outfit.id })}
                        className="rounded-lg border bg-background/40 text-left transition hover:border-indigo-400 disabled:opacity-40"
                        aria-label={`Add ${outfit.name}`}
                      >
                        <OutfitCollage items={outfit.items.slice(0, 4)} />
                        <p className="truncate px-2 pb-2 text-xs font-medium">{outfit.name}</p>
                      </button>
                    );
                  })}
                </div>
              )
            )}

            {source === "suggest" && (
              <div>
                <form onSubmit={suggest} className="flex gap-2">
                  <Input
                    aria-label="Describe the occasion"
                    placeholder="e.g. first date at a cocktail bar"
                    value={prompt}
                    onChange={(event) => setPrompt(event.target.value)}
                  />
                  <Button type="submit" disabled={suggesting}>
                    {suggesting ? <Loader2 className="animate-spin" /> : <Sparkles />} Suggest
                  </Button>
                </form>
                {suggestions && suggestions.length === 0 && (
                  <p className="mt-3 text-sm text-muted-foreground">No suggestions for that. Try different words or add more clothes.</p>
                )}
                {suggestions && suggestions.length > 0 && (
                  <div className="mt-3 grid grid-cols-3 sm:grid-cols-4 gap-2">
                    {suggestions.map((suggestion, index) => {
                      const pieces = SLOT_ORDER.flatMap((slot) => suggestion.outfit[slot] ? [suggestion.outfit[slot]!] : []);
                      const ids = pieces.map((piece) => piece.id);
                      const used = taken.has(signature(ids));
                      const items = pieces.map((piece) => ({ url: piece.url, category: wardrobe.get(piece.id)?.category ?? "18" }));
                      return (
                        <button
                          key={`${signature(ids)}-${index}`}
                          type="button"
                          disabled={used}
                          onClick={() => addOption({ label: "", item_ids: ids, items })}
                          className="rounded-lg border bg-background/40 transition hover:border-indigo-400 disabled:opacity-40"
                          aria-label={`Add suggestion ${index + 1}`}
                        >
                          <OutfitCollage items={items} />
                          <p className="px-2 pb-2 text-xs text-muted-foreground">{Math.round(suggestion.score * 100)}% match</p>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {source === "items" && (
              <div>
                <ItemPicker selected={picked} onChange={setPicked} max={8} />
                <div className="mt-3 flex justify-end">
                  <Button type="button" size="sm" disabled={picked.length === 0} onClick={addPicked}>
                    <Plus /> Add as option
                  </Button>
                </div>
              </div>
            )}
          </section>
        )}

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="button" disabled={options.length < 2 || submitting} onClick={submit}>
            {submitting && <Loader2 className="animate-spin" />} Create poll and get link
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
