// Login/logout: exchanges email+password for an API session token kept in an httpOnly cookie.
// The browser never sees the token; the catch-all proxy forwards it as a Bearer header.
import type { NextRequest } from "next/server";
import { SESSION_COOKIE } from "@/lib/proxy";

export const dynamic = "force-dynamic";

function secure(req: NextRequest): boolean {
  return req.nextUrl.protocol === "https:" || req.headers.get("x-forwarded-proto") === "https";
}

export async function POST(req: NextRequest): Promise<Response> {
  const apiUrl = process.env.API_URL;
  if (!apiUrl) return Response.json({ detail: "API_URL is not configured" }, { status: 500 });
  let upstream: Response;
  try {
    upstream = await fetch(`${apiUrl.replace(/\/+$/, "")}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: await req.text(),
      cache: "no-store",
    });
  } catch (e) {
    return Response.json({ detail: `API unreachable: ${e instanceof Error ? e.message : e}` }, { status: 502 });
  }
  const body = await upstream.json();
  if (!upstream.ok) return Response.json(body, { status: upstream.status });

  const maxAge = Math.max(0, Math.floor((Date.parse(body.expires_at) - Date.now()) / 1000));
  const cookie = [
    `${SESSION_COOKIE}=${body.token}`,
    "Path=/",
    "HttpOnly",
    "SameSite=Lax",
    `Max-Age=${maxAge}`,
    ...(secure(req) ? ["Secure"] : []),
  ].join("; ");
  return Response.json({ user: body.user }, { headers: { "Set-Cookie": cookie } });
}

export async function DELETE(req: NextRequest): Promise<Response> {
  const apiUrl = process.env.API_URL;
  const token = req.cookies.get(SESSION_COOKIE)?.value;
  if (apiUrl && token) {
    await fetch(`${apiUrl.replace(/\/+$/, "")}/auth/logout`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    }).catch(() => undefined); // cookie is cleared regardless
  }
  return Response.json(
    { status: "ok" },
    { headers: { "Set-Cookie": `${SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0` } },
  );
}
