import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Bookmark, Check, Footprints, RotateCcw, Shirt, Sparkles, Wand2 } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { ChatItem, ChatMessage, ChatOutfit } from "./types";
import { TOOL_NAMES } from "./types";

export function ItemThumb({ item, className }: { item: ChatItem | undefined; className?: string }) {
  return (
    <div className={cn("relative overflow-hidden rounded-lg bg-tile shrink-0", className)}>
      {item?.url ? (
        <img src={item.url} alt={item.name} loading="lazy" className="size-full object-contain" />
      ) : (
        <div className="flex size-full items-center justify-center text-zinc-500">
          <Shirt className="size-1/2" aria-hidden />
        </div>
      )}
    </div>
  );
}

function ItemChip({ item, id }: { item: ChatItem | undefined; id: string }) {
  if (!item) {
    return <span className="text-muted-foreground">an item that's no longer in your wardrobe</span>;
  }
  return (
    <span
      className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-indigo-400/30 bg-indigo-500/10 py-0.5 pl-0.5 pr-2 align-middle text-[13px] font-medium text-brand-soft"
      title={`${item.name} · ${item.category_name}`}
      data-item-id={id}
    >
      <ItemThumb item={item} className="size-5 rounded-full" />
      <span className="truncate">{item.name}</span>
    </span>
  );
}

// Turns "[item:12]" citations into chips and keeps everything else as text
function withChips(text: string, items: Record<string, ChatItem>, keyPrefix: string): ReactNode[] {
  const parts = text.split(/(\[item:\d+\])/g);
  return parts.map((part, index) => {
    const match = /^\[item:(\d+)\]$/.exec(part);
    if (match) return <ItemChip key={`${keyPrefix}-${index}`} id={match[1]} item={items[match[1]]} />;
    return <Fragment key={`${keyPrefix}-${index}`}>{part}</Fragment>;
  });
}

// Short answers only need paragraphs and simple "- " lists
export function MessageBody({ message }: { message: ChatMessage }) {
  const blocks = message.content.split(/\n{2,}/).filter((block) => block.trim());
  return (
    <div className="space-y-2 leading-relaxed">
      {blocks.map((block, blockIndex) => {
        const lines = block.split("\n");
        const isList = lines.length > 1 && lines.slice(1).every((line) => /^\s*[-*•]\s+/.test(line));
        if (isList || lines.every((line) => /^\s*[-*•]\s+/.test(line))) {
          const [lead, ...rest] = /^\s*[-*•]\s+/.test(lines[0]) ? ["", ...lines] : lines;
          return (
            <div key={blockIndex}>
              {lead && <p>{withChips(lead, message.items, `l${blockIndex}`)}</p>}
              <ul className="mt-1 list-disc space-y-1 pl-5 marker:text-brand">
                {rest.map((line, lineIndex) => (
                  <li key={lineIndex}>{withChips(line.replace(/^\s*[-*•]\s+/, ""), message.items, `${blockIndex}-${lineIndex}`)}</li>
                ))}
              </ul>
            </div>
          );
        }
        return (
          <p key={blockIndex} className="whitespace-pre-line">
            {withChips(block, message.items, `p${blockIndex}`)}
          </p>
        );
      })}
    </div>
  );
}

export function ToolTrail({ tools }: { tools: string[] }) {
  if (!tools.length) return null;
  return (
    <p className="mt-2 flex items-center gap-1 text-[11px] uppercase tracking-wide text-muted-foreground">
      <Sparkles className="size-3" aria-hidden />
      Checked {tools.map((tool) => TOOL_NAMES[tool] ?? tool).join(" · ")}
    </p>
  );
}

export function ItemStrip({ message }: { message: ChatMessage }) {
  const inOutfits = new Set(message.outfits.flatMap((outfit) => outfit.item_ids));
  const items = message.item_ids.filter((id) => !inOutfits.has(id)).map((id) => message.items[String(id)]).filter(Boolean);
  if (!items.length) return null;
  return (
    <ul className="mt-3 flex gap-2 overflow-x-auto pb-1" aria-label="Items mentioned">
      {items.map((item) => (
        <li key={item.id} className="w-20 shrink-0">
          <ItemThumb item={item} className="aspect-square w-full" />
          <p className="mt-1 truncate text-[11px] text-muted-foreground" title={item.name}>{item.name}</p>
        </li>
      ))}
    </ul>
  );
}

interface OutfitCardProps {
  outfit: ChatOutfit;
  items: Record<string, ChatItem>;
  index: number;
  busy: boolean;
  worn: boolean;
  saved: boolean;
  onWear: () => void;
  onSave: () => void;
  onUndo: () => void;
}

export function OutfitCard({ outfit, items, index, busy, worn, saved, onWear, onSave, onUndo }: OutfitCardProps) {
  const pieces = outfit.item_ids.map((id) => items[String(id)]).filter(Boolean);
  const isLog = outfit.kind === "worn";
  return (
    <div className="mt-3 overflow-hidden rounded-xl border bg-background/60">
      <div className="flex items-center justify-between gap-2 px-3 pt-2.5 text-xs">
        <span className="flex items-center gap-1.5 font-medium">
          {isLog ? <Footprints className="size-3.5 text-success" aria-hidden /> : <Wand2 className="size-3.5 text-brand" aria-hidden />}
          {isLog ? "Logged as worn" : index === 0 ? "Top pick" : `Option ${index + 1}`}
        </span>
        {!isLog && outfit.score !== null && (
          <span className="text-muted-foreground" title="How well the pieces go together and match the request">
            {Math.round(outfit.score * 100)}% match
          </span>
        )}
      </div>
      <ul className="flex gap-2 overflow-x-auto p-3">
        {pieces.map((item) => (
          <li key={item.id} className="w-24 shrink-0 sm:w-28">
            <ItemThumb item={item} className="aspect-square w-full" />
            <p className="mt-1 truncate text-xs" title={item.name}>{item.name}</p>
            <p className="truncate text-[11px] text-muted-foreground">{item.category_name}</p>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2 border-t px-3 py-2">
        {isLog ? (
          worn ? (
            <Button size="sm" variant="ghost" onClick={onUndo} disabled={busy}>
              <RotateCcw /> Undo
            </Button>
          ) : (
            <span className="py-1.5 text-xs text-muted-foreground">Undone</span>
          )
        ) : (
          <>
            <Button size="sm" onClick={onWear} disabled={busy || worn}>
              {worn ? <Check /> : <Footprints />} {worn ? "Worn today" : "Wear this"}
            </Button>
            <Button size="sm" variant="outline" onClick={onSave} disabled={busy || saved}>
              {saved ? <Check /> : <Bookmark />} {saved ? "Saved" : "Save outfit"}
            </Button>
            <Button size="sm" variant="ghost" asChild>
              <Link to={`/try-on?items=${outfit.item_ids.join(",")}`}>Try on</Link>
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
