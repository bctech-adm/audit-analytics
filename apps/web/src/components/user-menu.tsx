"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ROLE_LABEL, useMe } from "@/lib/me";

export function UserMenu() {
  const pathname = usePathname();
  const me = useMe();
  if (pathname === "/login" || !me) return null;

  async function logout() {
    await fetch("/api/session", { method: "DELETE" });
    // full reload: drops the cached user and every in-memory page state
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = "/login";
  }

  return (
    <div className="ml-auto flex items-center gap-4">
      <Link href="/pengguna" className="hover:underline">
        {me.role === "admin" ? "Pengguna" : "Akun saya"}
      </Link>
      <span className="muted">
        {me.name} · {ROLE_LABEL[me.role] ?? me.role}
      </span>
      <button className="btn-outline" onClick={logout}>
        Keluar
      </button>
    </div>
  );
}
