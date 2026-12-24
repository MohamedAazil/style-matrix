import PublicLayout from "@/components/PublicLayout";
import OutfitCollage from "@/components/social/OutfitCollage";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState, PageLoading } from "@/components/ui/page-states";
import { Textarea } from "@/components/ui/textarea";
import { ApiError, errorMessage } from "@/lib/apiError";
import { getBrowserToken, publicJson } from "@/lib/publicApi";
import { relativeTime } from "@/lib/social/format";
import type { PollPublic } from "@/lib/social/types";
import { CheckCircle2, Clock, Crown, Loader2, Lock, Vote } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

const COMMENT_MAX = 280;
const letter = (position: number) => String.fromCharCode(65 + position);

// Public page: no login. It shows only the outfit photos the poll was made with.
export default function PollVote() {
  const { token = "" } = useParams();
  const [poll, setPoll] = useState<PollPublic | null>(null);
  const [error, setError] = useState<{ status: number; message: string } | null>(null);
  const [choice, setChoice] = useState<number | null>(null);
  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");

  const headers = useCallback(() => ({ "X-Voter-Token": getBrowserToken() }), []);

  const load = useCallback(() => publicJson<PollPublic>(`/social/polls/${encodeURIComponent(token)}`, "GET", undefined, headers())
    .then((data) => {
      setPoll(data);
      setError(null);
    })
    .catch((err) => setError({ status: err instanceof ApiError ? err.status : 0, message: errorMessage(err) })), [token, headers]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    const previous = document.title;
    document.title = poll ? `${poll.question} · Style Matrix` : "Help pick an outfit · Style Matrix";
    return () => {
      document.title = previous;
    };
  }, [poll]);

  const submit = async () => {
    if (choice === null) return;
    setSubmitting(true);
    setSubmitError("");
    try {
      const data = await publicJson<PollPublic>(`/social/polls/${encodeURIComponent(token)}/vote`, "POST",
        { option: choice, comment: comment.trim() || null }, headers());
      setPoll(data);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 409 || err.status === 410)) {
        await load();
      }
      setSubmitError(errorMessage(err, "Couldn't save your vote. Please try again."));
    } finally {
      setSubmitting(false);
    }
  };

  if (error && !poll) {
    return (
      <PublicLayout>
        {error.status === 404 ? (
          <EmptyState icon={Vote} title="This poll doesn't exist" description="The link may be wrong, or the owner deleted the poll.">
            <Button asChild variant="secondary"><Link to="/login">Make your own outfit poll</Link></Button>
          </EmptyState>
        ) : (
          <EmptyState icon={Vote} title="Couldn't load the poll" description={error.message}>
            <Button variant="secondary" onClick={load}>Try again</Button>
          </EmptyState>
        )}
      </PublicLayout>
    );
  }

  if (!poll) {
    return <PublicLayout><PageLoading /></PublicLayout>;
  }

  const voted = poll.my_vote !== null;
  const showResults = poll.results !== null;
  const best = showResults ? Math.max(0, ...poll.results!.map((row) => row.votes)) : 0;
  const canVote = poll.status === "open" && !voted;

  return (
    <PublicLayout>
      <div className="mb-6 text-center">
        <p className="text-sm text-brand">A friend needs your eye</p>
        <h1 className="mt-1 text-2xl md:text-3xl font-bold tracking-tight text-balance">{poll.question}</h1>
        <div className="mt-3 flex flex-wrap items-center justify-center gap-2 text-sm text-muted-foreground">
          {poll.status === "open" ? (
            <Badge variant="success"><Clock />Closes {relativeTime(poll.expires_at)}</Badge>
          ) : (
            <Badge variant="secondary"><Lock />Voting has ended</Badge>
          )}
          {showResults && poll.total_votes !== null && <span>{poll.total_votes} vote{poll.total_votes === 1 ? "" : "s"}</span>}
        </div>
      </div>

      {voted && (
        <div role="status" className="mb-5 flex items-center justify-center gap-2 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-success">
          <CheckCircle2 className="size-4" /> Thanks! You voted for option {letter(poll.my_vote!)}.
        </div>
      )}

      <div role={canVote ? "radiogroup" : undefined} aria-label="Outfit options" className="grid grid-cols-2 gap-3 md:gap-4">
        {poll.options.map((option) => {
          const row = poll.results?.find((entry) => entry.position === option.position);
          const selected = canVote ? choice === option.position : poll.my_vote === option.position;
          const leading = showResults && row && best > 0 && row.votes === best;
          const name = option.label || `Option ${letter(option.position)}`;
          const body = (
            <>
              <span className={`absolute left-2 top-2 z-10 grid size-7 place-items-center rounded-full text-sm font-bold ${selected ? "bg-indigo-500 text-white" : "bg-black/60 text-white"}`}>
                {selected ? <CheckCircle2 className="size-4" /> : letter(option.position)}
              </span>
              {leading && (
                <span className="absolute right-2 top-2 z-10 inline-flex items-center gap-1 rounded-full bg-amber-400 px-2 py-0.5 text-[11px] font-semibold text-black">
                  <Crown className="size-3" /> Top pick
                </span>
              )}
              <OutfitCollage items={option.items} />
              <div className="p-3">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="truncate text-sm font-medium">{name}</span>
                  {row && <span className="text-sm font-semibold tabular-nums">{row.percent}%</span>}
                </div>
                {row && (
                  <div className="mt-2 h-2 overflow-hidden rounded-full bg-muted" aria-hidden>
                    <div className={`h-full rounded-full transition-all duration-700 ${leading ? "bg-amber-400" : "bg-indigo-400"}`} style={{ width: `${row.percent}%` }} />
                  </div>
                )}
              </div>
            </>
          );
          const frame = `relative block w-full overflow-hidden rounded-2xl border bg-card text-left transition ${selected ? "border-indigo-400 ring-2 ring-indigo-400/60" : ""}`;
          return canVote ? (
            <button
              key={option.position}
              type="button"
              role="radio"
              aria-checked={selected}
              aria-label={name}
              onClick={() => setChoice(option.position)}
              className={`${frame} hover:border-indigo-400/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring`}
            >
              {body}
            </button>
          ) : (
            <div key={option.position} className={frame}>{body}</div>
          );
        })}
      </div>

      {canVote && (
        <div className="sticky bottom-0 mt-6 -mx-4 border-t bg-background/90 px-4 pt-4 pb-[max(1rem,env(safe-area-inset-bottom))] backdrop-blur md:static md:mx-0 md:rounded-2xl md:border md:bg-card md:p-5">
          <label htmlFor="poll-comment" className="text-sm font-medium">Add a note <span className="font-normal text-muted-foreground">(optional)</span></label>
          <Textarea
            id="poll-comment"
            value={comment}
            maxLength={COMMENT_MAX}
            rows={2}
            placeholder="e.g. The blazer makes it! Maybe swap the shoes."
            onChange={(event) => setComment(event.target.value)}
            className="mt-1.5"
          />
          <div className="mt-1 text-right text-xs text-muted-foreground">{comment.length}/{COMMENT_MAX}</div>
          {submitError && <p role="alert" className="mt-2 text-sm text-danger">{submitError}</p>}
          <Button className="mt-3 w-full" size="lg" disabled={choice === null || submitting} onClick={submit}>
            {submitting && <Loader2 className="animate-spin" />}
            {choice === null ? "Tap an outfit to vote" : `Vote for option ${letter(choice)}`}
          </Button>
          <p className="mt-2 text-center text-xs text-muted-foreground">Anonymous. One vote per browser.</p>
        </div>
      )}

      {!canVote && !voted && poll.status !== "open" && submitError && (
        <p role="alert" className="mt-4 text-center text-sm text-danger">{submitError}</p>
      )}

      <div className="mt-10 rounded-2xl border bg-card/60 p-5 text-center">
        <p className="font-semibold">Never stand in front of the wardrobe stuck again</p>
        <p className="mt-1 text-sm text-muted-foreground">Style Matrix builds outfits from the clothes you already own.</p>
        <Button asChild className="mt-4"><Link to="/login">Try it free</Link></Button>
      </div>
    </PublicLayout>
  );
}
