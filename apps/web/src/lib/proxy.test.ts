import { describe, expect, it } from "vitest";
import { buildUpstreamUrl, pickHeaders } from "./proxy";

describe("buildUpstreamUrl", () => {
  it("joins base, path segments and query", () => {
    expect(buildUpstreamUrl("http://api:8000", ["runs", "abc", "findings"], "?test_code=benford")).toBe(
      "http://api:8000/runs/abc/findings?test_code=benford",
    );
  });

  it("strips trailing slashes and omits an empty query", () => {
    expect(buildUpstreamUrl("http://api:8000/", ["templates"], "")).toBe("http://api:8000/templates");
    expect(buildUpstreamUrl("http://api:8000//", ["templates"], "?")).toBe("http://api:8000/templates");
  });

  it("keeps file-like segments and encodes unsafe characters", () => {
    expect(buildUpstreamUrl("http://api:8000", ["runs", "r1", "findings.csv"], "")).toBe(
      "http://api:8000/runs/r1/findings.csv",
    );
    expect(buildUpstreamUrl("http://x", ["a b", "c?d"], "")).toBe("http://x/a%20b/c%3Fd");
  });

  it("preserves comma lists in the query", () => {
    expect(buildUpstreamUrl("http://x", ["uploads", "u", "rows"], "?row_index=3,7")).toBe(
      "http://x/uploads/u/rows?row_index=3,7",
    );
  });
});

describe("pickHeaders", () => {
  it("copies only the listed headers", () => {
    const src = new Headers({
      "content-type": "text/csv",
      "content-disposition": 'attachment; filename="f.csv"',
      "set-cookie": "x=1",
    });
    const out = pickHeaders(src, ["content-type", "content-disposition"]);
    expect(out.get("content-type")).toBe("text/csv");
    expect(out.get("content-disposition")).toBe('attachment; filename="f.csv"');
    expect(out.has("set-cookie")).toBe(false);
  });
});
