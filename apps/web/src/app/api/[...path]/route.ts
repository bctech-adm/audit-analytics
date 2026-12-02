// Runtime proxy: browser -> /api/<path> -> ${API_URL}/<path>, injecting X-API-Key.
// Env is read per request, so the same image works in every environment.
import type { NextRequest } from "next/server";
import {
  PASSTHROUGH_REQUEST_HEADERS,
  PASSTHROUGH_RESPONSE_HEADERS,
  buildUpstreamUrl,
  pickHeaders,
} from "@/lib/proxy";

export const dynamic = "force-dynamic";

type Ctx = { params: Promise<{ path: string[] }> };

async function proxy(req: NextRequest, ctx: Ctx): Promise<Response> {
  const apiUrl = process.env.API_URL;
  if (!apiUrl) return Response.json({ detail: "API_URL is not configured" }, { status: 500 });

  const { path } = await ctx.params;
  const url = buildUpstreamUrl(apiUrl, path, req.nextUrl.search);
  const headers = pickHeaders(req.headers, PASSTHROUGH_REQUEST_HEADERS);
  headers.set("X-API-Key", process.env.API_KEY ?? "");

  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: req.method,
      headers,
      // Buffered so multipart bodies (incl. boundary) are forwarded byte-for-byte.
      body: req.method === "GET" ? undefined : await req.arrayBuffer(),
      cache: "no-store",
      redirect: "manual",
    });
  } catch (e) {
    const reason = e instanceof Error ? e.message : String(e);
    return Response.json({ detail: `API unreachable: ${reason}` }, { status: 502 });
  }

  return new Response(upstream.body, {
    status: upstream.status,
    headers: pickHeaders(upstream.headers, PASSTHROUGH_RESPONSE_HEADERS),
  });
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
