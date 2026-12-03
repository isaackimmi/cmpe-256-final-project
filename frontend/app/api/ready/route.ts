import { forwardToBackend } from "../../../lib/proxy";

export const maxDuration = 60;

export function GET(request: Request) {
  return forwardToBackend(request, "/ready");
}
