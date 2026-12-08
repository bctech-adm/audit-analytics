"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ErrorBox } from "@/components/ui";
import { api, errorText, putJson } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { ROLE_LABEL, useMe } from "@/lib/me";

type Member = { id: string; name: string; role: string; active: boolean; added_at: string };
type Person = { id: string; name: string; role: string };

const MANAGERS = ["manager", "partner", "admin"];

export default function TeamPage() {
  const { id } = useParams<{ id: string }>();
  const me = useMe();
  const [members, setMembers] = useState<Member[]>([]);
  const [people, setPeople] = useState<Person[]>([]);
  const [pick, setPick] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Member[]>(`/engagements/${id}/members`).then(setMembers).catch((e) => setError(errorText(e)));
  }, [id]);
  useEffect(() => {
    load();
    api<Person[]>("/users/directory").then(setPeople).catch((e) => setError(errorText(e)));
  }, [load]);

  const canManage = !!me && MANAGERS.includes(me.role);
  const ids = members.map((m) => m.id);

  async function save(next: string[]) {
    setError(null);
    try {
      setMembers(await putJson<Member[]>(`/engagements/${id}/members`, { user_ids: next }));
      setPick("");
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href={`/engagements/${id}`} className="muted text-sm hover:underline">
          ← Kembali ke penugasan
        </Link>
        <h1 className="text-2xl font-semibold">Tim penugasan</h1>
        <p className="muted text-sm">
          Hanya anggota tim (dan admin) yang dapat melihat penugasan ini beserta data, hasil uji, dan kertas kerjanya.
          Perubahan tim tercatat di audit log.
        </p>
      </div>
      <ErrorBox message={error} />
      <section className="card flex flex-col gap-4">
        <table className="tbl">
          <thead>
            <tr>
              <th>Nama</th>
              <th>Peran</th>
              <th>Ditambahkan</th>
              {canManage && <th />}
            </tr>
          </thead>
          <tbody>
            {members.map((m) => (
              <tr key={m.id} className={m.active ? "" : "opacity-50"}>
                <td>{m.name}</td>
                <td>{ROLE_LABEL[m.role] ?? m.role}</td>
                <td>{formatDate(m.added_at)}</td>
                {canManage && (
                  <td>
                    {(m.id !== me?.id || me?.role === "admin") && (
                      <button className="btn-outline text-xs" onClick={() => save(ids.filter((x) => x !== m.id))}>
                        Keluarkan
                      </button>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {canManage ? (
          <div className="flex flex-wrap items-center gap-3">
            <select className="input" value={pick} onChange={(e) => setPick(e.target.value)} aria-label="Pilih anggota">
              <option value="">Pilih rekan…</option>
              {people
                .filter((p) => !ids.includes(p.id))
                .map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} · {ROLE_LABEL[p.role] ?? p.role}
                  </option>
                ))}
            </select>
            <button className="btn" disabled={!pick} onClick={() => save([...ids, pick])}>
              Tambah ke tim
            </button>
          </div>
        ) : (
          <p className="muted text-sm">Hanya manajer, partner, atau admin yang dapat mengubah tim.</p>
        )}
      </section>
    </div>
  );
}
