export const maxDuration = 60;

import { forwardToBackend } from "../../../../lib/proxy";

export function POST(request: Request) {
  return forwardToBackend(request, "/agent/feedback");
}
