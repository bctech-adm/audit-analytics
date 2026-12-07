"use client";

import { useCallback, useEffect, useState } from "react";
import { ErrorBox } from "@/components/ui";
import { api, errorText, patchJson, postJson } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { ROLE_LABEL, useMe } from "@/lib/me";

type User = { id: string; email: string; name: string; role: string; active: boolean; created_at: string };

const ROLES = Object.keys(ROLE_LABEL);

function ChangePassword() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null);
    setError(null);
    try {
      await postJson("/auth/password", { current_password: current, new_password: next });
      setCurrent("");
      setNext("");
      setMsg("Kata sandi diganti.");
    } catch (err) {
      setError(errorText(err));
    }
  }

  return (
    <form onSubmit={submit} className="card flex flex-wrap items-end gap-3">
      <h2 className="w-full font-semibold">Ganti kata sandi</h2>
      <label className="flex flex-col gap-1 text-sm">
        Kata sandi lama
        <input className="input" type="password" autoComplete="current-password" required value={current}
          onChange={(e) => setCurrent(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Kata sandi baru (min. 8)
        <input className="input" type="password" autoComplete="new-password" minLength={8} required value={next}
          onChange={(e) => setNext(e.target.value)} />
      </label>
      <button className="btn" type="submit">Simpan</button>
      {msg && <span className="text-sm">{msg}</span>}
      <div className="w-full"><ErrorBox message={error} /></div>
    </form>
  );
}

function UserAdmin({ meId }: { meId: string }) {
  const [users, setUsers] = useState<User[]>([]);
  const [form, setForm] = useState({ email: "", name: "", role: "staff", password: "" });
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => api<User[]>("/users").then(setUsers).catch((e) => setError(errorText(e))), []);
  useEffect(() => {
    load();
  }, [load]);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await load();
    } catch (e) {
      setError(errorText(e));
    }
  }

  function resetPassword(u: User) {
    const password = window.prompt(`Kata sandi baru untuk ${u.name} (min. 8 karakter):`);
    if (password) run(() => patchJson(`/users/${u.id}`, { password }));
  }

  return (
    <section className="card flex flex-col gap-4">
      <h2 className="font-semibold">Pengguna</h2>
      <ErrorBox message={error} />
      <table className="tbl">
        <thead>
          <tr>
            <th>Nama</th>
            <th>Email</th>
            <th>Peran</th>
            <th>Status</th>
            <th>Dibuat</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr key={u.id} className={u.active ? "" : "opacity-50"}>
              <td>{u.name}</td>
              <td>{u.email}</td>
              <td>
                <select className="input" value={u.role} disabled={u.id === meId}
                  onChange={(e) => run(() => patchJson(`/users/${u.id}`, { role: e.target.value }))}>
                  {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                </select>
              </td>
              <td>{u.active ? "Aktif" : "Nonaktif"}</td>
              <td>{formatDate(u.created_at)}</td>
              <td className="flex gap-2">
                <button className="btn-outline text-xs" onClick={() => resetPassword(u)}>Reset sandi</button>
                {u.id !== meId && (
                  <button className="btn-outline text-xs"
                    onClick={() => run(() => patchJson(`/users/${u.id}`, { active: !u.active }))}>
                    {u.active ? "Nonaktifkan" : "Aktifkan"}
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            await postJson("/users", form);
            setForm({ email: "", name: "", role: "staff", password: "" });
          });
        }}
      >
        <label className="flex flex-col gap-1 text-sm">
          Nama
          <input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Email
          <input className="input" type="email" required value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Peran
          <select className="input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
            {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Kata sandi awal (min. 8)
          <input className="input" type="password" autoComplete="new-password" minLength={8} required
            value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </label>
        <button className="btn" type="submit">Tambah pengguna</button>
      </form>
    </section>
  );
}

export default function UsersPage() {
  const me = useMe();
  if (!me) return null;
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold">{me.role === "admin" ? "Pengguna" : "Akun saya"}</h1>
        <p className="muted text-sm">
          {me.name} · {ROLE_LABEL[me.role]} · {me.tenant}. Perubahan pengguna tercatat di audit log.
        </p>
      </div>
      <ChangePassword />
      {me.role === "admin" && <UserAdmin meId={me.id} />}
    </div>
  );
}
