import { Cover } from "@/components/ui/Cover";

/** Persistent bottom player. Placeholder only: the playback engine arrives in T19/T20, UI wiring in T36. */
export function PlayerBar() {
  return (
    <footer
      aria-label="Player"
      className="fixed inset-x-0 bottom-0 z-10 flex h-player items-center gap-4 border-t border-line bg-surface px-4 md:px-6"
    >
      <div className="flex w-1/3 min-w-0 items-center gap-3">
        <Cover className="h-14 w-14 shrink-0" />
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold">Nothing playing</p>
          <p className="truncate text-xs text-muted">Pick a song to start listening</p>
        </div>
      </div>
      <div className="flex flex-1 flex-col items-center gap-2">
        <div className="flex items-center gap-3">
          <button type="button" disabled aria-label="Previous" className="h-8 w-8 rounded-full text-muted disabled:opacity-40">
            ⏮
          </button>
          <button type="button" disabled aria-label="Play" className="grid h-10 w-10 place-items-center rounded-full bg-accent text-on-accent disabled:opacity-40">
            ▶
          </button>
          <button type="button" disabled aria-label="Next" className="h-8 w-8 rounded-full text-muted disabled:opacity-40">
            ⏭
          </button>
        </div>
        <div className="flex w-full max-w-xl items-center gap-3 text-xs text-faint">
          <span>0:00</span>
          <div role="progressbar" aria-label="Playback position" aria-valuemin={0} aria-valuemax={100} aria-valuenow={0} className="h-1 flex-1 rounded-full bg-raised" />
          <span>0:00</span>
        </div>
      </div>
      <div className="hidden w-1/3 justify-end text-xs text-faint md:flex">Quality: Standard</div>
    </footer>
  );
}
