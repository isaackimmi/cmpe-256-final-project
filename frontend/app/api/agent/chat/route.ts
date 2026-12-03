import { forwardToBackend } from "../../../../lib/proxy";

export const maxDuration = 300;

export async function POST(request: Request) {
  return forwardToBackend(request, "/agent/chat");
}
