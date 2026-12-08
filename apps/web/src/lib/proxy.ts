// Pure helpers for the server-side API proxy (src/app/api/[...path]/route.ts).

/** Build the upstream URL: `${apiUrl}/<path>?<query>`. */
export function buildUpstreamUrl(apiUrl: string, path: string[], search: string): string {
  const base = apiUrl.replace(/\/+$/, "");
  const p = path.map(encodeURIComponent).join("/");
  const q = search && search !== "?" ? (search.startsWith("?") ? search : `?${search}`) : "";
  return `${base}/${p}${q}`;
}

/** httpOnly cookie holding the API session token (set by /api/session). */
export const SESSION_COOKIE = "aa_session";

/** Response headers passed back to the browser. */
export const PASSTHROUGH_RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "x-content-type-options",
  "content-security-policy",
];

/** Request headers forwarded upstream (content-type carries the multipart boundary). */
export const PASSTHROUGH_REQUEST_HEADERS = ["content-type", "accept"];

export function pickHeaders(source: Headers, names: string[]): Headers {
  const out = new Headers();
  for (const name of names) {
    const v = source.get(name);
    if (v !== null) out.set(name, v);
  }
  return out;
}
