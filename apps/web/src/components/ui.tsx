const NEUTRAL = "bg-gray-100 text-gray-800 dark:bg-gray-800 dark:text-gray-100";
const AMBER = "bg-amber-100 text-amber-900 dark:bg-amber-900/50 dark:text-amber-100";
const BLUE = "bg-blue-100 text-blue-900 dark:bg-blue-900/50 dark:text-blue-100";
const GREEN = "bg-green-100 text-green-900 dark:bg-green-900/50 dark:text-green-100";
const RED = "bg-red-100 text-red-900 dark:bg-red-900/50 dark:text-red-100";
const TEAL = "bg-teal-100 text-teal-900 dark:bg-teal-900/50 dark:text-teal-100";

const TONES: Record<string, string> = {
  uploaded: NEUTRAL,
  queued: NEUTRAL,
  mapping: AMBER,
  warning: AMBER,
  validating: BLUE,
  processing: BLUE,
  running: BLUE,
  info: BLUE,
  ingested: TEAL,
  done: GREEN,
  failed: RED,
  error: RED,
};

/** Colored pill for an upload/run status or a severity. */
export function Badge({ value }: { value: string }) {
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${TONES[value] ?? NEUTRAL}`}>
      {value}
    </span>
  );
}

export function ErrorBox({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="mb-4 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-900 dark:border-red-800 dark:bg-red-950 dark:text-red-100">
      {message}
    </div>
  );
}

export function Hash({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div className="text-sm">
      <span className="text-black/60 dark:text-white/60">{label}: </span>
      <span className="mono">{value ?? "-"}</span>
    </div>
  );
}
