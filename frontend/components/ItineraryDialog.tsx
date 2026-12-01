"use client";

import { LoaderCircle, Sparkles } from "lucide-react";
import type { Recommendation, Vote } from "../lib/types";
import { plannerStyles } from "./plannerStyles";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "./ui/Dialog";
import { Button } from "./ui/Button";
import { Alert } from "./ui/Alert";
import { Badge } from "./ui/Badge";
import { ScrollArea } from "./ui/ScrollArea";
import { ToggleGroup, ToggleGroupItem } from "./ui/ToggleGroup";

interface Props {
  destination: string;
  results: Recommendation[];
  votes: Record<string, Vote>;
  acceptedVotes: Record<string, Vote>;
  names: Record<string, string>;
  generated: boolean;
  dirty: boolean;
  summary?: string;
  open: boolean;
  setOpen: (open: boolean) => void;
  enabled: boolean;
  busy: boolean;
  error: string | null;
  canGenerate: boolean;
  change: (id: string, value: Vote | "", name: string) => void;
  generate: () => void;
  retry: () => void;
}

export function ItineraryDialog({ destination, results, votes, acceptedVotes, names, generated, dirty,
  summary, open, setOpen, enabled, busy, error, canGenerate, change, generate, retry }: Props) {
  const visible = new Set(results.map(p => p.id));
  const saved = Object.entries(votes).filter(([id, vote]) => !visible.has(id) || vote === "dislike");
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" disabled={!enabled} className="rounded-lg bg-[#0865db] text-white hover:bg-[#075cc5]">
          <Sparkles aria-hidden="true" className="size-4" /> Build itinerary
        </Button>
      </DialogTrigger>
      <DialogContent aria-busy={busy}>
        <header className="min-w-0 pb-3">
          <DialogTitle className="text-xl font-semibold">Your {destination} itinerary</DialogTitle>
          <DialogDescription className="text-sm text-(--muted)">
            Choose places you like or dislike, then {generated ? "update" : "generate"} your itinerary to apply your preferences.
          </DialogDescription>
        </header>
        <ScrollArea className="min-w-0" viewportClassName="max-h-[50dvh]">
          <ol>
            {results.map(place => (
              <li key={place.id} className="grid min-w-0 gap-2 border-b border-(--edge) py-3">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <strong className="min-w-0 wrap-anywhere">{place.rank}. {place.name}</strong>
                  {votes[place.id] === "like" && <Badge>{acceptedVotes[place.id] === "like" ? "Kept" : "Like pending"}</Badge>}
                  {votes[place.id] === "dislike" && <Badge>Dislike pending</Badge>}
                </div>
                <p className="text-sm text-(--muted)">{place.explanation}</p>
                <ToggleGroup type="single" aria-label={`Rate ${place.name}`} value={votes[place.id] ?? ""}
                  disabled={busy} onValueChange={value => change(place.id, value as Vote | "", place.name)} className="flex gap-2">
                  <ToggleGroupItem value="like">Like</ToggleGroupItem>
                  <ToggleGroupItem value="dislike">Dislike</ToggleGroupItem>
                </ToggleGroup>
              </li>
            ))}
          </ol>
          {!results.length && <p className="py-3 text-sm">No places in this view. Undo a preference or explore another map area.</p>}
          {saved.length > 0 && <section aria-label="Saved preferences" className="grid min-w-0 gap-2 pt-3">
            <h3 className="text-sm font-semibold">Saved preferences</h3>
            {saved.map(([id, vote]) => (
              <Button key={id} variant="ghost" disabled={busy}
                className="h-auto min-h-9 w-full min-w-0 justify-start text-left whitespace-normal wrap-anywhere"
                onClick={() => change(id, "", names[id] ?? id)}>
                Undo {vote} for {names[id] ?? id}
              </Button>
            ))}
          </section>}
        </ScrollArea>
        <footer className="grid min-w-0 gap-2 pt-3">
          <div className={`h-0.5 overflow-hidden rounded-full ${busy ? "bg-(--tint)" : ""}`} aria-hidden="true">
            {busy && <div className="itinerary-progress h-full rounded-full bg-(--blue)" />}
          </div>
          <span role="status" className="min-h-10 text-sm text-(--muted)">
            {busy ? "Applying your preferences. Your current places stay visible." : dirty ? "You have preferences waiting to be applied." : summary ?? "Your preferences are applied only when you generate."}
          </span>
          {error && <Alert>{error} <Button variant="outline" disabled={busy} onClick={retry}>Retry</Button></Alert>}
          <Button className={`${plannerStyles.primaryButton} ${busy ? "disabled:opacity-100" : ""}`}
            aria-busy={busy} disabled={busy || !canGenerate} onClick={generate}>
            {busy && <LoaderCircle aria-hidden="true" className="itinerary-spinner size-4" />}
            {busy ? (generated ? "Updating itinerary…" : "Generating itinerary…") : (generated ? "Update itinerary" : "Generate itinerary")}
          </Button>
          <DialogClose asChild><Button variant="outline" className="w-full">Close</Button></DialogClose>
        </footer>
      </DialogContent>
    </Dialog>
  );
}
