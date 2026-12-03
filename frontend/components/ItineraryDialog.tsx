"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp, Check, ExternalLink, LoaderCircle, MapPin, Sparkles, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { INITIAL_ITINERARY_PROMPT } from "../lib/itinerary";
import type { ChatTurn, PlanStop, Recommendation, Vote } from "../lib/types";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "./ui/Dialog";
import { Button } from "./ui/Button";
import { Alert } from "./ui/Alert";
import { ItineraryLoading } from "./ItineraryLoading";
import { ItineraryDays, itineraryDays } from "./ItineraryDays";

interface Props {
  destination: string;
  results: Recommendation[];
  votes: Record<string, Vote>;
  acceptedVotes: Record<string, Vote>;
  names: Record<string, string>;
  turns: ChatTurn[];
  generated: boolean;
  dirty: boolean;
  open: boolean;
  setOpen: (open: boolean) => void;
  enabled: boolean;
  busy: boolean;
  error: string | null;
  canGenerate: boolean;
  change: (id: string, value: Vote | "", name: string) => void;
  send: (message: string) => void;
  retry: () => void;
}

export function ItineraryDialog({ destination, results, votes, acceptedVotes, names, turns, generated, dirty,
  open, setOpen, enabled, busy, error, canGenerate, change, send, retry }: Props) {
  const [message, setMessage] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const responseStart = useRef<HTMLDivElement>(null);
  const conversation = useRef<HTMLDivElement>(null);
  useEffect(() => { setMessage(""); }, [turns.length]);
  useEffect(() => {
    if (!open) return;
    const target = busy && turns.length ? bottom.current : responseStart.current;
    const viewport = conversation.current;
    if (target && viewport) {
      viewport.scrollTo({ top: target.getBoundingClientRect().top - viewport.getBoundingClientRect().top + viewport.scrollTop, behavior: "instant" });
    }
  }, [turns.length, busy, open]);
  const latest = turns.at(-1);
  const days = itineraryDays(latest?.response.stops ?? []);
  const pending = Object.keys({ ...acceptedVotes, ...votes }).filter(id => votes[id] !== acceptedVotes[id]);
  const placeNames = { ...Object.fromEntries(results.map(p => [p.id, p.name])), ...names };
  const displayed = latest?.response.stops ?? [];
  const visible = new Set(displayed.map(p => p.id));
  const saved = Object.entries(votes).filter(([id]) => !visible.has(id));

  function submit() {
    if (busy || (!message.trim() && !canGenerate)) return;
    send(message.trim() || (generated ? "Update my days with these preferences. Keep my favorites and tell me what's new." : "Plan my days around these places. Give me a thoughtful mix and explain your choices."));
  }
  function jumpToDay(day: number) {
    const viewport = conversation.current;
    const section = viewport?.querySelector<HTMLElement>(`#itinerary-day-${day}`);
    if (viewport && section) {
      viewport.scrollTo({ top: section.getBoundingClientRect().top - viewport.getBoundingClientRect().top + viewport.scrollTop - 20, behavior: "instant" });
      section.focus({ preventScroll: true });
    }
  }
  function card(place: Recommendation | PlanStop, previousIds?: Set<string>) {
    const stop = "day" in place ? place : null;
    const fresh = previousIds && !previousIds.has(place.id);
    return <article aria-label={place.name} className="min-w-0 rounded-xl border border-(--edge) bg-(--surface) p-4 sm:p-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-medium text-(--muted)">
        {fresh && <span className="text-(--blue)">New addition</span>}
        {acceptedVotes[place.id] === "like" && <span className="inline-flex items-center gap-1"><Check className="size-3" aria-hidden="true" /> Favorite kept</span>}
      </div>
      <h4 className="mt-1 text-base leading-snug font-semibold wrap-anywhere sm:text-lg">{place.name}</h4>
      <div className="mt-1 flex items-start gap-1 text-xs text-(--muted)"><MapPin className="mt-px size-3 shrink-0" aria-hidden="true" />
        <span>{[place.category || "Place to explore", place.locality].filter(Boolean).join(" · ")}</span>
      </div>
      <p className="mt-2 text-sm leading-relaxed text-(--muted)">{stop?.description ?? place.explanation}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {(["like", "dislike"] as const).map(vote => <Button key={vote} variant="outline" size="sm" disabled={busy}
          aria-label={`${vote === "like" ? "Like" : "Dislike"} ${place.name}`} aria-pressed={votes[place.id] === vote}
          className="min-h-10 rounded-lg border-(--edge) aria-pressed:border-(--blue) aria-pressed:bg-(--tint) aria-pressed:text-(--blue)"
          onClick={() => change(place.id, votes[place.id] === vote ? "" : vote, place.name)}>
          {vote === "like" ? <ThumbsUp aria-hidden="true" /> : <ThumbsDown aria-hidden="true" />}{vote === "like" ? "Like" : "Dislike"}
        </Button>)}
        <a className="ml-auto inline-flex min-h-10 items-center gap-1 rounded-md px-1 text-xs text-(--blue) underline-offset-4 hover:underline"
          href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${place.name} ${place.lat},${place.lng}`)}`} target="_blank" rel="noreferrer">
          Look it up <ExternalLink className="size-3" aria-hidden="true" /><span className="sr-only"> (opens in a new tab)</span>
        </a>
      </div>
    </article>;
  }

  return <Dialog open={open} onOpenChange={setOpen}>
    <DialogTrigger asChild><Button size="sm" disabled={!enabled} className="rounded-lg bg-[#0865db] text-white hover:bg-[#075cc5]">
      <Sparkles aria-hidden="true" className="size-4" /> Build itinerary
    </Button></DialogTrigger>
    <DialogContent className="fixed top-1/2 left-1/2 z-50 grid h-[min(54rem,94dvh)] w-[min(56rem,96vw)] min-w-0 -translate-1/2 grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden rounded-2xl bg-(--surface) text-(--ink) shadow-xl">
      <header className="border-b border-(--edge) px-5 py-4 sm:px-7">
        <div className="flex items-start justify-between gap-3">
          <div><DialogTitle className="text-xl font-semibold">Your {destination} travel buddy</DialogTitle>
            <DialogDescription className="mt-1 text-sm text-(--muted)">{latest ? `${days.length} ${days.length === 1 ? "day" : "days"} · ${latest.response.stops.length} places to explore` : "A first plan to discover, then make your own."}</DialogDescription></div>
          <DialogClose asChild><Button variant="ghost" size="icon" aria-label="Close itinerary"><X aria-hidden="true" /></Button></DialogClose>
        </div>
        {days.length > 1 && <nav aria-label="Jump to day" className="mt-4 flex gap-2 overflow-x-auto pb-1">
          {days.map(([day, places]) => <Button key={day} type="button" variant="outline" disabled={busy} className="min-h-10 rounded-lg border-(--edge) px-3 hover:bg-(--tint)"
            onClick={() => jumpToDay(day)} aria-label={`Day ${day}, ${places.length} stops`}><span className="font-semibold">Day {day}</span><span className="text-xs text-(--muted)">{places.length} stops</span></Button>)}
        </nav>}
      </header>
      <div ref={conversation} className="min-h-0 overflow-y-auto overscroll-contain px-4 py-6 sm:px-7 [scrollbar-color:var(--edge)_transparent]">
        <section aria-label="Planning conversation" className="mx-auto max-w-[44rem] space-y-6">
          {!latest && (error ? <div className="mx-auto max-w-sm py-12 text-center">
            <MapPin className="mx-auto mb-4 size-8 text-(--muted)" aria-hidden="true" />
            <h2 className="text-lg font-semibold">Let's give your first plan another try</h2>
            <p className="mt-2 text-sm leading-relaxed text-(--muted)">Your trip is saved. Retry below when you're ready.</p>
          </div> : <ItineraryLoading />)}
          {turns.map((turn, index) => {
            const active = index === turns.length - 1;
            const previousIds = index > 0 ? new Set(turns[index - 1].response.stops.map(s => s.id)) : undefined;
            if (!active) return <details key={index} className="border-b border-(--edge) pb-3 text-sm text-(--muted)">
              <summary className="cursor-pointer py-2">Earlier plan · {turn.response.title}</summary>
              {turn.message !== INITIAL_ITINERARY_PROMPT && <p className="mt-2 whitespace-pre-wrap text-sm">You: {turn.message}</p>}
              <ol className="mt-3 space-y-1 pl-4">{turn.response.stops.map(p => <li key={p.id}>Day {p.day} · {p.period}: {p.name}</li>)}</ol>
            </details>;
            return <div key={index} className="space-y-5">
              {turn.message !== INITIAL_ITINERARY_PROMPT && <div className="ml-auto max-w-[85%] rounded-xl bg-(--tint) p-3 text-sm leading-relaxed">
                <p className="mb-1 text-xs font-semibold text-(--muted)">You</p><p className="whitespace-pre-wrap wrap-anywhere">{turn.message}</p>
                {!!turn.feedback.length && <p className="mt-2 text-xs text-(--muted)">{turn.feedback.filter(v => v.vote === "like").length} likes · {turn.feedback.filter(v => v.vote === "dislike").length} dislikes sent</p>}
              </div>}
              <div ref={responseStart}>
                <h2 className="text-lg font-semibold">{turn.response.title}</h2>
                {turn.response.stops.length && turn.response.message.length > 240 ? <details className="mt-1 text-sm text-(--muted)"><summary className="cursor-pointer py-1 text-xs underline-offset-4 hover:underline">Notes from your buddy</summary>
                  <p className="mt-1 max-w-[65ch] whitespace-pre-wrap leading-relaxed">{turn.response.message}</p>
                </details> : <p className="mt-2 text-sm leading-relaxed text-(--muted)">{turn.response.message}</p>}
              </div>
              <ItineraryDays stops={turn.response.stops} renderPlace={place => card(place, previousIds)} />
            </div>;
          })}
          {!!saved.length && <details className="text-sm text-(--muted)"><summary className="cursor-pointer py-2">Saved preferences ({saved.length})</summary>
            <div className="mt-2 flex flex-wrap gap-2">{saved.map(([id, vote]) => <Button key={id} variant="outline" disabled={busy}
              className="h-auto min-h-10 min-w-0 rounded-lg whitespace-normal text-left" onClick={() => change(id, "", placeNames[id] ?? id)}>
              <X className="size-3" aria-hidden="true" /> Undo {vote}: {placeNames[id] ?? id}</Button>)}</div>
          </details>}
          <div role="status" aria-live="polite" className="text-sm text-(--muted)">
            {busy && <span className={latest ? "inline-flex items-center gap-2" : "sr-only"}><LoaderCircle className="itinerary-spinner size-4" aria-hidden="true" />
              Putting your days together…</span>}
            {!busy && latest && <span className="sr-only">{latest.response.title}. {latest.response.update_summary}</span>}
          </div>
          <div ref={bottom} />
        </section>
      </div>
      {latest ? <form className="border-t border-(--edge) px-4 pt-3 pb-4 sm:px-7" onSubmit={event => { event.preventDefault(); submit(); }}>
        {!!pending.length && <div aria-label="Pending preferences" className="mb-3 flex max-h-28 flex-wrap gap-2 overflow-y-auto">
          {pending.map(id => <Button key={id} type="button" variant="outline" disabled={busy}
            className="h-auto min-h-10 max-w-full min-w-0 rounded-lg border-(--edge) text-left whitespace-normal"
            aria-label={`${votes[id] === "like" ? "Keep" : votes[id] === "dislike" ? "Skip" : "Undo preference"}: ${placeNames[id] ?? id} (cancel pending preference)`}
            onClick={() => change(id, acceptedVotes[id] ?? "", placeNames[id] ?? id)}>
            {votes[id] === "like" ? <ThumbsUp aria-hidden="true" /> : votes[id] === "dislike" ? <ThumbsDown aria-hidden="true" /> : <X aria-hidden="true" />}
            <span className="wrap-anywhere">{votes[id] === "like" ? "Keep" : votes[id] === "dislike" ? "Skip" : "Undo preference"}: {placeNames[id] ?? id}</span>
            <X aria-hidden="true" className="size-3" />
          </Button>)}
        </div>}
        {error && <Alert>{error} <Button type="button" variant="outline" disabled={busy} onClick={retry}>Retry</Button></Alert>}
        <label htmlFor="planner-message" className="sr-only">Message your travel buddy</label>
        <div className="flex items-end gap-2 rounded-xl border border-(--edge) p-2 focus-within:border-(--blue)">
          <textarea id="planner-message" rows={2} maxLength={2000} value={message} disabled={busy}
            className="min-h-12 min-w-0 flex-1 resize-none bg-transparent px-2 py-1 text-sm leading-relaxed caret-(--blue) outline-none placeholder:text-(--muted)"
            placeholder="Two relaxed days, more parks, and somewhere for coffee…"
            onChange={event => setMessage(event.target.value)}
            onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }} />
          <Button type="submit" aria-label={generated ? "Update plan" : "Plan my days"} disabled={busy || (!message.trim() && !canGenerate)}
            className="min-h-11 rounded-lg bg-[#0865db] px-3 text-white hover:bg-[#075cc5]">
            {busy ? <LoaderCircle aria-hidden="true" className="itinerary-spinner size-4" /> : <ArrowUp aria-hidden="true" className="size-4" />}
            <span className="hidden sm:inline">{generated ? "Update plan" : "Plan my days"}</span>
          </Button>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-(--muted)">{dirty ? "Your feedback will be applied when you send. " : ""}AI suggestions · Check hours and travel before visiting.</p>
      </form> : <footer className="border-t border-(--edge) px-5 py-4 sm:px-7">
        {error ? <Alert>{error} <Button type="button" variant="outline" disabled={busy} onClick={retry}>Retry</Button></Alert>
          : <p className="text-center text-sm text-(--muted)">First, discover the places. Then like, skip, and fine-tune your days.</p>}
      </footer>}
    </DialogContent>
  </Dialog>;
}
