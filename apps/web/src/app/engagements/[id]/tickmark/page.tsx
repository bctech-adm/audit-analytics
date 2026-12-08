"use client";

// A3 tick marks & cross-references: the engagement legend, marks per working-paper item
// (JE-4/5/6, lead-sheet line, adjustment) and one-way cross-refs between items. Every save is a
// new insert-only version on the server and is audit-logged; marks count in the sign-off hash.
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ErrorBox } from "@/components/ui";
import { api, errorText, postJson } from "@/lib/api";
import { TARGET_KINDS, linksOf, marksOf, parseTarget, targetHref, targetLabel } from "@/lib/tickmarks";
import type { TargetKind, Workpaper, WpKind } from "@/lib/types";

type Option = { ref: string; label: string };
type Targets = Record<TargetKind, Option[]>;

async function fetchData(id: string): Promise<{ wp: Workpaper; targets: Targets }> {
  const [wp, ev] = await Promise.all([
    api<Workpaper>(`/engagements/${id}/workpaper`),
    api<{ targets: Omit<Targets, "adjustment"> }>(`/engagements/${id}/evidence`),
  ]);
  const adjustment = wp.entries.adjustment.map((e) => ({ ref: e.ref, label: e.data.reason }));
  return { wp, targets: { ...ev.targets, adjustment } };
}

function TargetPicker({ targets, value, onChange }: { targets: Targets; value: string; onChange: (t: string) => void }) {
  const cur = parseTarget(value);
  const kind = cur?.kind ?? ((value.split(":")[0] || "finding") as TargetKind);
  const opts = targets[kind] ?? [];
  return (
    <span className="flex flex-wrap gap-2">
      <select className="input" value={kind} onChange={(e) => onChange(`${e.target.value}:`)}>
        {(Object.keys(TARGET_KINDS) as TargetKind[]).map((k) => (
          <option key={k} value={k}>
            {TARGET_KINDS[k]}
          </option>
        ))}
      </select>
      <select className="input min-w-64" value={cur?.ref ?? ""} onChange={(e) => onChange(`${kind}:${e.target.value}`)}>
        <option value="">{opts.length ? "— pilih —" : "— belum ada entri —"}</option>
        {opts.map((o) => (
          <option key={o.ref} value={o.ref}>
            {o.label ? `${o.ref} — ${o.label.slice(0, 60)}` : o.ref}
          </option>
        ))}
      </select>
    </span>
  );
}

export default function TickmarkPage() {
  const { id } = useParams<{ id: string }>();
  const [d, setD] = useState<{ wp: Workpaper; targets: Targets } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [target, setTarget] = useState("finding:");
  const [symbols, setSymbols] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [linkTo, setLinkTo] = useState("finding:");
  const [newSym, setNewSym] = useState({ symbol: "", meaning: "" });

  const load = useCallback(() => fetchData(id).then(setD).catch((e) => setError(errorText(e))), [id]);

  function select(wp: Workpaper | undefined, t: string) {
    setTarget(t);
    const m = wp && parseTarget(t) ? marksOf(wp, t) : null;
    setSymbols(m?.symbols ?? []);
    setNote(m?.note ?? "");
  }
  const pick = (t: string) => select(d?.wp, t);

  useEffect(() => {
    fetchData(id)
      .then((data) => {
        setD(data);
        // "#kind:ref" from the ✎ link on a working-paper row preselects that item
        const t = decodeURIComponent(window.location.hash.slice(1));
        if (parseTarget(t)) select(data.wp, t);
      })
      .catch((e) => setError(errorText(e)));
  }, [id]);

  async function post(kind: WpKind, ref: string | null, data: object): Promise<boolean> {
    setError(null);
    try {
      await postJson(`/engagements/${id}/workpaper`, { kind, ref, data });
      await load();
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    }
  }

  if (!d) return <div>{error ? <ErrorBox message={error} /> : <p className="text-sm">Memuat…</p>}</div>;
  const { wp, targets } = d;
  const valid = !!parseTarget(target);
  const existing = valid ? marksOf(wp, target) : null;
  const links = valid ? linksOf(wp, target) : { out: [], back: [] };
  const toggle = (s: string) => setSymbols((ss) => (ss.includes(s) ? ss.filter((x) => x !== s) : [...ss, s]));

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Tick mark &amp; referensi silang</h1>
        <p className="muted text-sm">
          Tanda dipasang pada item kertas kerja (JE-4/5/6, baris LK, penyesuaian), bukan pada baris GL mentah. Setiap
          perubahan menjadi versi baru, tercatat di audit log, dan membuat paraf yang sudah ada kedaluwarsa. Legenda dan
          referensi silang ikut tercantum di KKP (sheet &quot;Legenda&quot;).
        </p>
      </div>
      <ErrorBox message={error} />

      <section className="card flex flex-col gap-3">
        <h2 className="h2 mb-0">Tandai item</h2>
        <TargetPicker targets={targets} value={target} onChange={pick} />
        {valid && (
          <>
            <div className="flex flex-wrap gap-2">
              {wp.legend.map((l) => (
                <button
                  key={l.symbol}
                  type="button"
                  title={l.meaning}
                  className={`chip ${symbols.includes(l.symbol) ? "chip-on" : ""}`}
                  onClick={() => toggle(l.symbol)}
                >
                  <span className="font-semibold">{l.symbol}</span> {l.meaning}
                </button>
              ))}
            </div>
            <input className="input" placeholder="Catatan (opsional)" value={note} onChange={(e) => setNote(e.target.value)} />
            <div className="flex flex-wrap items-center gap-2">
              <button className="btn" disabled={symbols.length === 0} onClick={() => post("tickmark", target, { symbols, note })}>
                Simpan tanda
              </button>
              {existing && (
                <button
                  className="btn-outline"
                  onClick={async () => {
                    if (await post("tickmark", target, { deleted: true })) pick(target);
                  }}
                >
                  Hapus tanda
                </button>
              )}
              <Link href={targetHref(id, target)} className="text-sm underline">
                Buka {targetLabel(target)}
              </Link>
            </div>

            <h3 className="mt-2 text-sm font-semibold">Referensi silang dari {targetLabel(target)}</h3>
            {links.out.length === 0 && <p className="muted text-sm">Belum ada.</p>}
            <ul className="text-sm">
              {links.out.map((x) => (
                <li key={x.ref} className="flex items-center gap-2">
                  → <Link href={targetHref(id, x.to)} className="underline">{targetLabel(x.to)}</Link>
                  <button
                    className="muted text-xs hover:underline"
                    onClick={() => post("xref", x.ref, { from_ref: target, to_ref: x.to, deleted: true })}
                  >
                    hapus
                  </button>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm">Tautkan ke</span>
              <TargetPicker targets={targets} value={linkTo} onChange={setLinkTo} />
              <button
                className="btn-outline"
                disabled={!parseTarget(linkTo) || linkTo === target}
                onClick={() => post("xref", null, { from_ref: target, to_ref: linkTo })}
              >
                Tambah referensi
              </button>
            </div>
            {links.back.length > 0 && (
              <p className="text-sm">
                Dirujuk oleh:{" "}
                {links.back.map((f, i) => (
                  <span key={f}>
                    {i > 0 && ", "}
                    <Link href={targetHref(id, f)} className="underline">
                      ← {targetLabel(f)}
                    </Link>
                  </span>
                ))}
              </p>
            )}
          </>
        )}
      </section>

      <section className="card flex flex-col gap-3">
        <h2 className="h2 mb-0">Legenda engagement</h2>
        <table className="tbl">
          <thead>
            <tr>
              <th>Simbol</th>
              <th>Arti</th>
              <th className="text-right">Dipakai</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {wp.legend.map((l) => (
              <tr key={l.symbol}>
                <td className="text-lg font-semibold">{l.symbol}</td>
                <td>
                  {l.meaning} {l.default && <span className="muted text-xs">(bawaan)</span>}
                </td>
                <td className="text-right">{l.used}</td>
                <td className="whitespace-nowrap text-right">
                  <button
                    className="btn-outline text-xs"
                    onClick={() => {
                      const meaning = window.prompt(`Arti simbol ${l.symbol}`, l.meaning);
                      if (meaning && meaning !== l.meaning) post("tickmark_legend", l.symbol, { meaning });
                    }}
                  >
                    Ubah
                  </button>{" "}
                  <button
                    className="btn-outline text-xs"
                    disabled={l.used > 0}
                    title={l.used > 0 ? "Masih dipakai, lepas dulu dari semua item" : undefined}
                    onClick={() => post("tickmark_legend", l.symbol, { deleted: true })}
                  >
                    Hapus
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <form
          className="flex flex-wrap gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            if (await post("tickmark_legend", newSym.symbol.trim(), { meaning: newSym.meaning }))
              setNewSym({ symbol: "", meaning: "" });
          }}
        >
          <input
            className="input w-20"
            placeholder="Simbol"
            maxLength={8}
            value={newSym.symbol}
            onChange={(e) => setNewSym({ ...newSym, symbol: e.target.value })}
          />
          <input
            className="input flex-1"
            placeholder="Arti"
            value={newSym.meaning}
            onChange={(e) => setNewSym({ ...newSym, meaning: e.target.value })}
          />
          <button className="btn" disabled={!newSym.symbol.trim() || !newSym.meaning.trim()}>
            Tambah simbol
          </button>
        </form>
      </section>

      <section className="card flex flex-col gap-3">
        <h2 className="h2 mb-0">Semua tanda</h2>
        {wp.entries.tickmark.length === 0 ? (
          <p className="muted text-sm">Belum ada tanda.</p>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>Item</th>
                <th>Tanda</th>
                <th>Catatan</th>
                <th>Oleh</th>
              </tr>
            </thead>
            <tbody>
              {wp.entries.tickmark.map((m) => (
                <tr key={m.ref}>
                  <td>
                    <button className="underline" onClick={() => pick(m.ref)}>
                      {targetLabel(m.ref)}
                    </button>
                  </td>
                  <td className="font-semibold">{m.data.symbols.join(" ")}</td>
                  <td className="text-xs">{m.data.note}</td>
                  <td className="text-xs">{m.author}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <h2 className="h2 mb-0 mt-2">Semua referensi silang</h2>
        {wp.entries.xref.length === 0 ? (
          <p className="muted text-sm">Belum ada referensi silang.</p>
        ) : (
          <ul className="text-sm">
            {wp.entries.xref.map((x) => (
              <li key={x.ref}>
                <Link href={targetHref(id, x.data.from_ref)} className="underline">
                  {targetLabel(x.data.from_ref)}
                </Link>{" "}
                →{" "}
                <Link href={targetHref(id, x.data.to_ref)} className="underline">
                  {targetLabel(x.data.to_ref)}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
