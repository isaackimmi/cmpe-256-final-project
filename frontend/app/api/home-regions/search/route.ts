export const maxDuration = 60;

import { forwardToBackend } from "../../../../lib/proxy";

export function GET(request: Request) {
  return forwardToBackend(request, "/home-regions/search");
}
