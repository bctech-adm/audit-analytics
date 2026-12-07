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

const LABELS: Record<string, string> = {
  uploaded: "diunggah",
  queued: "antre",
  mapping: "pemetaan",
  validating: "validasi",
  processing: "diproses",
  running: "berjalan",
  ingested: "tersimpan",
  done: "selesai",
  failed: "gagal",
  error: "error",
  warning: "peringatan",
  info: "info",
};

/** Colored pill for an upload/run status or a severity (label in Indonesian). */
export function Badge({ value }: { value: string }) {
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${TONES[value] ?? NEUTRAL}`}>
      {LABELS[value] ?? value}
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

type Status = "good" | "warning" | "critical" | "none";
const STATUS_ICON: Record<Status, string> = { good: "✓", warning: "!", critical: "✕", none: "–" };
const STATUS_COLOR: Record<Status, string> = {
  good: "var(--status-good)",
  warning: "var(--status-warning)",
  critical: "var(--status-critical)",
  none: "var(--muted)",
};

/** Status = colored icon + text label (never color alone). */
export function StatusLine({ status, children }: { status: Status; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-start gap-2 text-sm">
      <span
        aria-hidden
        className="mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[10px] font-bold text-white"
        style={{ background: STATUS_COLOR[status] }}
      >
        {STATUS_ICON[status]}
      </span>
      <span>{children}</span>
    </span>
  );
}

/** KPI tile, a button when it opens its details: label, value, optional sub-line and status. */
export function StatTile({
  label,
  value,
  sub,
  status = "none",
  onClick,
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  status?: Status;
  onClick?: () => void;
}) {
  const body = (
    <>
      <span className="muted text-xs font-medium">{label}</span>
      <span className="text-3xl font-semibold tracking-tight">{value}</span>
      {status === "none" ? (
        <span className="muted text-xs">{sub}</span>
      ) : (
        <StatusLine status={status}>
          <span className="muted text-xs">{sub}</span>
        </StatusLine>
      )}
    </>
  );
  if (!onClick) return <div className="card flex flex-col gap-1">{body}</div>;
  return (
    <button className="card flex flex-col gap-1 text-left transition hover:-translate-y-0.5" onClick={onClick}>
      {body}
    </button>
  );
}
