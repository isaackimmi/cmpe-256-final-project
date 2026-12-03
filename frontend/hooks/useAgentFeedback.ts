"use client";

import { useMutation } from "@tanstack/react-query";
import { fetchJson } from "../lib/api";
import type { ChatRequest, ChatResponse, FeedbackRequest, FeedbackResponse } from "../lib/types";

export function useAgentFeedback() {
  return useMutation({
    retry: false,
    networkMode: "always",
    mutationFn: (request: FeedbackRequest | ChatRequest) =>
      fetchJson<FeedbackResponse | ChatResponse>("message" in request ? "/api/agent/chat" : "/api/agent/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
      }),
  });
}
