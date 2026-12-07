// The logged-in user (GET /auth/me), fetched once per page load.
import { useEffect, useState } from "react";
import { api } from "./api";

export type Me = { id: string; name: string; role: string; tenant: string };

export const ROLE_LABEL: Record<string, string> = {
  staff: "Staf",
  senior: "Senior",
  manager: "Manajer",
  partner: "Partner",
  admin: "Admin",
};

let cached: Promise<Me> | null = null;

export function useMe(): Me | null {
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => {
    cached ??= api<Me>("/auth/me");
    cached.then(setMe).catch(() => {
      cached = null;
    });
  }, []);
  return me;
}
