"use client";

import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useAgentFeedback } from "./useAgentFeedback";
import { errorMessage } from "../lib/api";
import { INITIAL_ITINERARY_PROMPT, votesIdentity } from "../lib/itinerary";
import type { Bounds, ChatRequest, ChatResponse, ChatTurn, FeedbackRequest, FeedbackResponse, Recommendation, RecommendationRequest, Vote } from "../lib/types";

interface Session {
  id: string;
  trip: Pick<RecommendationRequest, "tripworld_region_id" | "visited_place_ids" | "dest_month" | "home_region_id">;
  votes: Record<string, Vote>;
  acceptedVotes: Record<string, Vote>;
  names: Record<string, string>;
  accepted: FeedbackResponse | null;
  turns: ChatTurn[];
}

export function sessionRequest(session: Session, bounds?: Bounds): RecommendationRequest {
  return {
    ...session.trip,
    session_id: session.id,
    ...(bounds ? { bounds } : {}),
    ...(session.accepted ? { accepted_context: session.accepted.accepted_context } : {}),
  };
}

export function useItinerarySession() {
  const [session, setSession] = useState<Session | null>(null);
  const current = useRef<Session | null>(null);
  const inFlight = useRef<string | null>(null);
  const initialStarted = useRef<string | null>(null);
  const mutation = useAgentFeedback();
  const client = useQueryClient();
  function replace(next: Session | null) {
    current.current = next;
    setSession(next);
  }
  function clear() {
    replace(null);
    inFlight.current = null;
    initialStarted.current = null;
    mutation.reset();
  }
  function begin(trip: Session["trip"]) {
    inFlight.current = null;
    initialStarted.current = null;
    mutation.reset();
    replace({ id: crypto.randomUUID(), trip, votes: {}, acceptedVotes: {}, names: {}, accepted: null, turns: [] });
  }
  function stage(id: string, value: Vote | "", name: string) {
    const active = current.current;
    if (!active || inFlight.current === active.id) return;
    const votes = { ...active.votes };
    if (value) votes[id] = value;
    else delete votes[id];
    replace({ ...active, votes, names: { ...active.names, [id]: name } });
    if (mutation.isError) mutation.reset();
  }
  function submit(payload: FeedbackRequest | ChatRequest) {
    const active = current.current;
    if (!active || payload.session_id !== active.id || inFlight.current === active.id) return;
    inFlight.current = active.id;
    mutation.mutate(payload, {
      onSuccess(data) {
        const latest = current.current;
        if (!latest || latest.id !== payload.session_id) return;
        // Seed only the viewport for which generation actually returned results.
        const request: RecommendationRequest = {
          ...latest.trip, session_id: latest.id, accepted_context: data.accepted_context,
          ...(payload.bounds ? { bounds: payload.bounds } : {}),
        };
        client.setQueryData(["recommendations", request], data);
        replace({ ...latest, accepted: data,
          turns: "message" in payload && "stops" in data
            ? [...latest.turns, { message: payload.message, feedback: payload.feedback, response: data as ChatResponse }]
            : latest.turns,
          acceptedVotes: Object.fromEntries(payload.feedback.map(v => [v.place_id, v.vote])) });
      },
      onSettled() {
        if (inFlight.current === payload.session_id) inFlight.current = null;
      },
    });
  }
  function generate(results: Recommendation[], bounds?: Bounds) {
    const active = current.current;
    if (!active) return;
    submit({ ...sessionRequest(active, bounds), session_id: active.id,
      current_place_ids: results.map(p => p.id),
      feedback: Object.entries(active.votes).map(([place_id, vote]) => ({ place_id, vote })) });
  }
  function chat(message: string, results: Recommendation[]) {
    const active = current.current;
    if (!active) return;
    const history = active.turns.slice(-6).flatMap(turn => [
      { role: "user" as const, content: turn.message },
      { role: "assistant" as const, content: `${turn.response.title}: ${turn.response.message}\n${turn.response.stops.map(s => `Day ${s.day} ${s.period}: ${s.name} (${s.id})`).join("; ")}`.slice(0, 2000) },
    ]);
    submit({ ...sessionRequest(active), session_id: active.id, message, history,
      current_place_ids: results.map(p => p.id),
      feedback: Object.entries(active.votes).map(([place_id, vote]) => ({ place_id, vote })) });
  }
  function startPlan(results: Recommendation[]) {
    const active = current.current;
    if (!active || active.turns.length || initialStarted.current === active.id) return false;
    initialStarted.current = active.id;
    chat(INITIAL_ITINERARY_PROMPT, results);
    return true;
  }
  const belongs = mutation.variables?.session_id === session?.id;
  return {
    session, begin, clear, stage, generate, chat, startPlan,
    dirty: !!session && votesIdentity(session.votes) !== votesIdentity(session.acceptedVotes),
    busy: belongs && mutation.isPending,
    error: belongs && mutation.isError ? errorMessage(mutation.error, "feedback") : null,
    retry: () => { if (mutation.variables) submit(mutation.variables); },
  };
}
