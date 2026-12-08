import type { Metadata } from "next";
import Link from "next/link";
import { UserMenu } from "@/components/user-menu";
import "./globals.css";

export const metadata: Metadata = {
  title: "Audit Analytics",
  description: "Unggah, petakan, validasi, dan audit data keuangan klien",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="id" className="h-full antialiased">
      <body className="min-h-full flex flex-col">
        <header className="sticky top-0 z-30 border-b bg-surface" style={{ borderColor: "var(--line)" }}>
          <nav className="mx-auto flex h-14 max-w-7xl items-center gap-6 px-4 text-sm">
            <Link href="/" className="flex items-center gap-2.5 font-semibold tracking-tight">
              <span
                aria-hidden
                className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand text-xs font-bold text-white"
              >
                AA
              </span>
              Audit Analytics
            </Link>
            <Link href="/" className="hover:underline">
              Penugasan
            </Link>
            <Link href="/portofolio" className="hover:underline">
              Portofolio
            </Link>
            <Link href="/upload" className="hover:underline">
              Unggah data
            </Link>
            <UserMenu />
          </nav>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6">{children}</main>
      </body>
    </html>
  );
}
