import { DivergingBar, RingMeter } from "@/components/moat/charts";
import { ItemThumb, Section, SkeletonBlocks, StatTile } from "@/components/moat/shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { EmptyState, PageHeader } from "@/components/ui/page-states";
import { useToast } from "@/context/ToastContext";
import { useApi } from "@/hooks/useApi";
import { errorMessage } from "@/lib/apiError";
import { SLOT_LABELS } from "@/lib/categories";
import { isFeatureEnabled, useFeatures } from "@/lib/features";
import { CHART_COLORS, formatPercent, relativeTime, swatchColor } from "@/lib/moat/format";
import type { SuggestedOutfit, TasteColor, TasteCompare, TasteData } from "@/lib/moat/types";
import { useResource } from "@/lib/moat/useResource";
import { cn } from "@/lib/utils";
import {
  ArrowDown, ArrowUp, Bookmark, Footprints, Minus, Palette, RefreshCw, Sparkles, ThumbsDown, ThumbsUp, Wand2,
} from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

const SLOT_ORDER = ["fullbody", "top", "bottom", "outer", "shoes", "accessory"];

function PersonalizationSwitch({ enabled, onToggle, busy }: { enabled: boolean; onToggle: () => void; busy: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={enabled}
      aria-label="Use my taste to rank suggestions"
      onClick={onToggle}
      disabled={busy}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60",
        enabled ? "bg-emerald-500" : "bg-muted",
      )}
    >
      <span className={cn("inline-block size-5 rounded-full bg-white shadow transition-transform", enabled ? "translate-x-5" : "translate-x-0.5")} />
    </button>
  );
}

function ColorSwatches({ colors, empty }: { colors: TasteColor[]; empty: string }) {
  if (colors.length === 0) return <p className="text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="flex flex-wrap gap-2">
      {colors.map((entry) => {
        const color = swatchColor(entry.color);
        return (
          <li key={entry.color} className="flex items-center gap-2 rounded-full border bg-background/40 py-1 pl-1 pr-3 text-sm">
            <span
              className="size-6 rounded-full border border-white/20"
              style={{ background: color ?? "repeating-linear-gradient(45deg, #52525b 0 4px, #3f3f46 4px 8px)" }}
              aria-hidden="true"
            />
            <span className="capitalize">{entry.color}</span>
            <span className={cn("text-xs tabular-nums", entry.affinity >= 0 ? "text-success" : "text-highlight")}>
              {entry.affinity >= 0 ? "+" : ""}{Math.round(entry.affinity * 100)}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function OutfitStrip({ outfit, rank, showMove }: { outfit: SuggestedOutfit; rank: number; showMove: boolean }) {
  const pieces = SLOT_ORDER.filter((slot) => outfit.outfit[slot]).map((slot) => ({ slot, ...outfit.outfit[slot] }));
  const move = outfit.previous_rank !== undefined ? outfit.previous_rank - rank : 0;
  const adjustment = outfit.taste_adjustment ?? 0;
  return (
    <li className="flex items-center gap-3 rounded-xl border bg-background/40 p-2">
      <span className="grid size-7 shrink-0 place-items-center rounded-full bg-muted text-xs font-semibold">{rank + 1}</span>
      <div className="flex min-w-0 grow gap-1.5 overflow-x-auto">
        {pieces.map((piece) => (
          <img key={piece.slot} src={piece.url} alt={piece.slot} loading="lazy" className="size-12 shrink-0 rounded-lg bg-tile object-contain" />
        ))}
      </div>
      <div className="shrink-0 text-right">
        <div className="text-sm font-semibold tabular-nums">{Math.round(outfit.score * 100)}</div>
        {showMove && (
          <div className={cn("flex items-center justify-end gap-0.5 text-xs", move > 0 ? "text-success" : move < 0 ? "text-highlight" : "text-muted-foreground")}>
            {move > 0 ? <ArrowUp className="size-3" /> : move < 0 ? <ArrowDown className="size-3" /> : <Minus className="size-3" />}
            <span className="sr-only">{move > 0 ? `up ${move}` : move < 0 ? `down ${-move}` : "unchanged"}</span>
            <span aria-hidden="true">{move !== 0 ? Math.abs(move) : ""}</span>
            <span className="ml-1 tabular-nums">{adjustment >= 0 ? "+" : ""}{(adjustment * 100).toFixed(1)}</span>
          </div>
        )}
      </div>
    </li>
  );
}

function CompareTool({ ready }: { ready: boolean }) {
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const [prompt, setPrompt] = useState("");
  const [result, setResult] = useState<TasteCompare | null>(null);
  const [loading, setLoading] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setLoading(true);
    try {
      setResult(await apiJson<TasteCompare>("/moat/taste/compare", "POST", { prompt }));
    } catch (error) {
      showToast(errorMessage(error, "Couldn't compare suggestions."), { isError: true });
    } finally {
      setLoading(false);
    }
  };

  return (
    <Section title="See the difference" description="The same request ranked without and with your taste.">
      <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row">
        <label htmlFor="taste-compare-prompt" className="sr-only">What are you dressing for?</label>
        <Input
          id="taste-compare-prompt"
          value={prompt}
          maxLength={500}
          onChange={(event) => setPrompt(event.target.value)}
          placeholder="e.g. smart casual dinner"
          className="sm:flex-1"
        />
        <Button type="submit" disabled={loading}><Wand2 />{loading ? "Comparing…" : "Compare"}</Button>
      </form>
      {!ready && <p className="mt-3 text-sm text-muted-foreground">Your taste model needs a few more signals before it changes the ranking.</p>}
      {result && (
        result.baseline.length === 0 ? (
          <p className="mt-4 text-sm text-muted-foreground">No outfits came back. Add more clothes or try a different request.</p>
        ) : (
          <>
            <p className="mt-4 text-sm" aria-live="polite">
              {result.stats.applied
                ? `${result.stats.moved} of ${result.stats.outfits} outfits changed place${result.stats.top_changed ? ", including the top pick" : ""}.`
                : "Your taste didn't change this ranking yet."}
            </p>
            <div className="mt-3 grid gap-4 md:grid-cols-2">
              <div>
                <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Without your taste</h4>
                <ol className="space-y-2">
                  {result.baseline.map((outfit, index) => <OutfitStrip key={index} outfit={outfit} rank={index} showMove={false} />)}
                </ol>
              </div>
              <div>
                <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-success">With your taste</h4>
                <ol className="space-y-2">
                  {result.personalized.map((outfit, index) => <OutfitStrip key={index} outfit={outfit} rank={index} showMove={result.ready} />)}
                </ol>
              </div>
            </div>
          </>
        )
      )}
    </Section>
  );
}

export default function Taste() {
  const { data: features } = useFeatures();
  const { apiJson } = useApi();
  const { showToast } = useToast();
  const { data, setData, error, reload } = useResource<TasteData>("/moat/taste");
  const [toggling, setToggling] = useState(false);
  const [recomputing, setRecomputing] = useState(false);

  if (!isFeatureEnabled(features, "taste_model")) {
    return <EmptyState icon={Palette} title="Your taste is turned off" description="This feature isn't available right now." />;
  }

  const header = (
    <PageHeader title="Your taste" description="What Style Matrix has learned from your likes, saves and wears.">
      {data && (
        <Button
          variant="outline"
          size="sm"
          disabled={recomputing}
          onClick={async () => {
            setRecomputing(true);
            try {
              setData(await apiJson<TasteData>("/moat/taste/recompute", "POST"));
              showToast("Taste model updated");
            } catch (caught) {
              showToast(errorMessage(caught, "Couldn't update the model."), { isError: true });
            } finally {
              setRecomputing(false);
            }
          }}
        >
          <RefreshCw className={cn(recomputing && "animate-spin")} />
          Recompute
        </Button>
      )}
    </PageHeader>
  );

  if (error) {
    return (
      <div>
        {header}
        <EmptyState icon={Palette} title="Couldn't load your taste" description={errorMessage(error, "Please try again in a moment.")}>
          <Button onClick={reload}>Try again</Button>
        </EmptyState>
      </div>
    );
  }
  if (!data) {
    return (
      <div>
        {header}
        <SkeletonBlocks count={4} />
        <div className="mt-4 h-64 rounded-2xl border skeleton" />
      </div>
    );
  }

  const toggle = async () => {
    const next = !data.personalization_enabled;
    setToggling(true);
    setData({ ...data, personalization_enabled: next });
    try {
      await apiJson("/moat/taste/settings", "PUT", { personalization_enabled: next });
      showToast(next ? "Suggestions now follow your taste" : "Suggestions no longer use your taste");
    } catch (caught) {
      setData((current) => (current ? { ...current, personalization_enabled: !next } : current));
      showToast(errorMessage(caught, "Couldn't change the setting."), { isError: true });
    } finally {
      setToggling(false);
    }
  };

  const signalTotal = data.positive_count + data.negative_count;
  const progress = data.ready ? data.confidence : Math.min(signalTotal / Math.max(data.min_signals, 1), 1);
  const impact = data.recent_impact;
  const categoryLabel = (entry: { name: string; slot: string | null }) => entry.name;
  const categoryHint = (entry: { name: string; slot: string | null }) =>
    entry.slot ? `${entry.name} (${SLOT_LABELS[entry.slot as keyof typeof SLOT_LABELS] ?? entry.slot})` : entry.name;

  return (
    <div className="space-y-5">
      {header}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <Section title={data.ready ? "Model confidence" : "Learning your taste"}>
          <div className="flex flex-col items-center gap-4 text-center">
            <RingMeter
              value={progress}
              label={data.ready ? "Confidence" : "Progress to first model"}
              sublabel={data.ready ? "confidence" : `${signalTotal}/${data.min_signals} signals`}
              color={data.ready ? CHART_COLORS.emerald : CHART_COLORS.amber}
            />
            <p className="text-sm text-muted-foreground">
              {data.ready
                ? `It can move an outfit's score by up to ${Math.round(data.max_adjustment * progress * 100)} points of 100. More signals make it surer.`
                : `React to ${Math.max(data.min_signals - signalTotal, 0)} more outfits, or log what you wear, and your suggestions will start following your taste.`}
            </p>
            <div className="flex w-full items-center justify-between gap-3 rounded-xl bg-muted/50 p-3 text-left">
              <div>
                <p className="text-sm font-medium">Use my taste in suggestions</p>
                <p className="text-xs text-muted-foreground">Turn off to see neutral rankings.</p>
              </div>
              <PersonalizationSwitch enabled={data.personalization_enabled} onToggle={toggle} busy={toggling} />
            </div>
            {data.updated_at && <p className="text-xs text-muted-foreground">Updated {relativeTime(data.updated_at)}</p>}
          </div>
        </Section>

        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <StatTile icon={ThumbsUp} label="Likes" value={data.signals.likes} accent="emerald" />
            <StatTile icon={ThumbsDown} label="Dislikes" value={data.signals.dislikes} accent="rose" />
            <StatTile icon={Bookmark} label="Saved outfits" value={data.signals.saved_outfits} />
            <StatTile icon={Footprints} label="Wears" value={data.signals.wears} accent="amber" />
          </div>
          <Section title="Recent effect on suggestions" description="From your last suggestion requests.">
            {impact.runs === 0 ? (
              <p className="text-sm text-muted-foreground">
                No personalised suggestions yet. <Link to="/outfits" className="text-brand underline-offset-2 hover:underline">Ask for an outfit</Link> to see the model at work.
              </p>
            ) : (
              <dl className="grid grid-cols-3 gap-3 text-center">
                <div className="rounded-xl bg-muted/50 p-3">
                  <dt className="text-xs text-muted-foreground">Rankings changed</dt>
                  <dd className="text-lg font-semibold tabular-nums">{formatPercent(impact.reordered_share)}</dd>
                </div>
                <div className="rounded-xl bg-muted/50 p-3">
                  <dt className="text-xs text-muted-foreground">New top pick</dt>
                  <dd className="text-lg font-semibold tabular-nums">{formatPercent(impact.top_changed_share)}</dd>
                </div>
                <div className="rounded-xl bg-muted/50 p-3">
                  <dt className="text-xs text-muted-foreground">Avg score shift</dt>
                  <dd className="text-lg font-semibold tabular-nums">{(impact.average_adjustment * 100).toFixed(1)}</dd>
                </div>
              </dl>
            )}
            <p className="mt-2 text-xs text-muted-foreground">Based on {impact.runs} recent {impact.runs === 1 ? "request" : "requests"}.</p>
          </Section>
        </div>
      </div>

      {!data.ready && signalTotal === 0 ? (
        <EmptyState icon={Sparkles} title="Teach it what you like" description="Give a thumbs up or down to suggested outfits, save looks you love, and log what you wear.">
          <div className="flex flex-wrap justify-center gap-2">
            <Button asChild><Link to="/outfits">Get outfit ideas</Link></Button>
            <Button asChild variant="outline"><Link to="/calendar">Log what you wore</Link></Button>
          </div>
        </EmptyState>
      ) : (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <Section title="Categories" description="Positive means you lean towards it, negative away.">
              {data.top_categories.length + data.avoided_categories.length === 0 ? (
                <p className="text-sm text-muted-foreground">Not enough categorised items yet.</p>
              ) : (
                <div className="space-y-2.5">
                  {[...data.top_categories, ...data.avoided_categories].map((entry) => (
                    <DivergingBar key={entry.category} label={categoryLabel(entry)} hint={categoryHint(entry)} value={entry.affinity} />
                  ))}
                </div>
              )}
            </Section>
            <Section title="Colours" description="Set item colours in your wardrobe to sharpen this.">
              <div className="space-y-4">
                <div>
                  <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-success">Drawn to</h4>
                  <ColorSwatches colors={data.top_colors} empty="No favourite colours yet." />
                </div>
                <div>
                  <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-highlight">Less keen on</h4>
                  <ColorSwatches colors={data.avoided_colors} empty="Nothing you avoid so far." />
                </div>
              </div>
            </Section>
          </div>

          {data.ready && (
            <div className="grid gap-5 lg:grid-cols-2">
              <Section title="Most you" description="Pieces closest to your taste.">
                {data.loved_items.length === 0 ? (
                  <p className="text-sm text-muted-foreground">Nothing stands out yet.</p>
                ) : (
                  <div className="grid grid-cols-4 gap-3">
                    {data.loved_items.map((item) => (
                      <ItemThumb key={item.id} url={item.url} name={item.name} category={item.category}
                        detail={<Badge variant="success">+{Math.round(item.score * 100)}</Badge>} />
                    ))}
                  </div>
                )}
              </Section>
              <Section title="Least you" description="Pieces that rank lower for you.">
                {data.avoided_items.length === 0 ? (
                  <p className="text-sm text-muted-foreground">Nothing ranks low yet.</p>
                ) : (
                  <div className="grid grid-cols-4 gap-3">
                    {data.avoided_items.map((item) => (
                      <ItemThumb key={item.id} url={item.url} name={item.name} category={item.category}
                        detail={<Badge variant="destructive">{Math.round(item.score * 100)}</Badge>} />
                    ))}
                  </div>
                )}
              </Section>
            </div>
          )}
        </>
      )}

      <CompareTool ready={data.ready} />

      <div className="rounded-2xl border border-dashed p-4 text-sm text-muted-foreground">
        <p className="font-medium text-foreground">How to teach it more</p>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          <li>Thumbs up or down on suggestions in <Link to="/outfits" className="text-brand hover:underline">Outfit Ideas</Link>.</li>
          <li>Save outfits you'd happily wear again.</li>
          <li>Log what you actually wear in <Link to="/calendar" className="text-brand hover:underline">Wear history</Link>.</li>
        </ul>
        <p className="mt-2">Your taste model stays private and only ranks your own suggestions.</p>
      </div>
    </div>
  );
}
