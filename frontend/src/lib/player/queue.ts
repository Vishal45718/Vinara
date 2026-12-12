export type RepeatMode = "off" | "all" | "one";

export type QueueTrack = {
  id: string;
  title: string;
  artistName?: string;
  durationMs?: number;
  coverUrl?: string | null;
};

export type QueueState = {
  items: QueueTrack[];
  currentIndex: number;
  shuffle: boolean;
  shuffleOrder: number[];
  repeat: RepeatMode;
};

export const INITIAL_QUEUE_STATE: QueueState = {
  items: [],
  currentIndex: -1,
  shuffle: false,
  shuffleOrder: [],
  repeat: "off",
};

export type QueueAction =
  | { type: "SET_QUEUE"; items: QueueTrack[]; startIndex?: number; rng?: () => number }
  | { type: "ENQUEUE"; track: QueueTrack }
  | { type: "PLAY_NEXT"; track: QueueTrack }
  | { type: "REMOVE_AT"; index: number }
  | { type: "REORDER"; fromIndex: number; toIndex: number }
  | { type: "CLEAR" }
  | { type: "NEXT" }
  | { type: "PREVIOUS" }
  | { type: "JUMP_TO"; index: number }
  | { type: "TOGGLE_SHUFFLE"; rng?: () => number }
  | { type: "CYCLE_REPEAT" };

function buildShuffleOrder(length: number, currentIndex: number, rng: () => number = Math.random): number[] {
  const indices: number[] = [];
  for (let i = 0; i < length; i += 1) {
    if (i !== currentIndex) indices.push(i);
  }
  for (let i = indices.length - 1; i > 0; i -= 1) {
    const j = Math.floor(rng() * (i + 1));
    const tmp = indices[i];
    const swap = indices[j];
    if (tmp !== undefined && swap !== undefined) {
      indices[i] = swap;
      indices[j] = tmp;
    }
  }
  return currentIndex >= 0 && currentIndex < length ? [currentIndex, ...indices] : indices;
}

export function getCurrentTrack(state: QueueState): QueueTrack | null {
  if (state.currentIndex < 0 || state.currentIndex >= state.items.length) return null;
  return state.items[state.currentIndex] ?? null;
}

function getNextIndex(state: QueueState): number {
  const { items, currentIndex, shuffle, shuffleOrder, repeat } = state;
  if (items.length === 0 || currentIndex < 0) return -1;

  if (shuffle) {
    const pos = shuffleOrder.indexOf(currentIndex);
    if (pos >= 0 && pos + 1 < shuffleOrder.length) {
      return shuffleOrder[pos + 1] ?? -1;
    }
    return repeat === "all" && shuffleOrder.length > 0 ? (shuffleOrder[0] ?? -1) : -1;
  }

  if (currentIndex + 1 < items.length) return currentIndex + 1;
  return repeat === "all" ? 0 : -1;
}

function getPreviousIndex(state: QueueState): number {
  const { items, currentIndex, shuffle, shuffleOrder, repeat } = state;
  if (items.length === 0 || currentIndex < 0) return -1;

  if (shuffle) {
    const pos = shuffleOrder.indexOf(currentIndex);
    if (pos > 0) return shuffleOrder[pos - 1] ?? -1;
    return repeat === "all" && shuffleOrder.length > 0 ? (shuffleOrder[shuffleOrder.length - 1] ?? -1) : -1;
  }

  if (currentIndex - 1 >= 0) return currentIndex - 1;
  return repeat === "all" ? items.length - 1 : -1;
}

export function getNextTrack(state: QueueState): QueueTrack | null {
  if (state.repeat === "one") return getCurrentTrack(state);
  const nextIndex = getNextIndex(state);
  return nextIndex >= 0 ? (state.items[nextIndex] ?? null) : null;
}

export function hasNext(state: QueueState): boolean {
  return getNextIndex(state) >= 0;
}

export function hasPrevious(state: QueueState): boolean {
  return getPreviousIndex(state) >= 0;
}

export function queueReducer(state: QueueState, action: QueueAction): QueueState {
  switch (action.type) {
    case "SET_QUEUE": {
      if (action.items.length === 0) return { ...INITIAL_QUEUE_STATE, repeat: state.repeat, shuffle: state.shuffle };
      const startIndex = Math.max(0, Math.min(action.startIndex ?? 0, action.items.length - 1));
      return {
        ...state,
        items: [...action.items],
        currentIndex: startIndex,
        shuffleOrder: state.shuffle ? buildShuffleOrder(action.items.length, startIndex, action.rng) : [],
      };
    }

    case "ENQUEUE": {
      const items = [...state.items, action.track];
      const currentIndex = state.currentIndex === -1 ? 0 : state.currentIndex;
      const shuffleOrder = state.shuffle ? [...state.shuffleOrder, items.length - 1] : [];
      return { ...state, items, currentIndex, shuffleOrder };
    }

    case "PLAY_NEXT": {
      if (state.items.length === 0 || state.currentIndex < 0) {
        return {
          ...state,
          items: [action.track],
          currentIndex: 0,
          shuffleOrder: state.shuffle ? [0] : [],
        };
      }
      const insertAt = state.currentIndex + 1;
      const items = [...state.items.slice(0, insertAt), action.track, ...state.items.slice(insertAt)];
      const shuffleOrder = state.shuffle
        ? state.shuffleOrder.map((idx) => (idx >= insertAt ? idx + 1 : idx))
        : [];
      if (state.shuffle) {
        const curPos = shuffleOrder.indexOf(state.currentIndex);
        shuffleOrder.splice(curPos + 1, 0, insertAt);
      }
      return { ...state, items, shuffleOrder };
    }

    case "REMOVE_AT": {
      if (action.index < 0 || action.index >= state.items.length) return state;
      const items = state.items.filter((_, idx) => idx !== action.index);
      if (items.length === 0) {
        return { ...INITIAL_QUEUE_STATE, repeat: state.repeat, shuffle: state.shuffle };
      }
      let currentIndex = state.currentIndex;
      if (action.index < currentIndex) currentIndex -= 1;
      else if (action.index === currentIndex && currentIndex >= items.length) currentIndex = items.length - 1;

      const shuffleOrder = state.shuffle
        ? state.shuffleOrder.filter((idx) => idx !== action.index).map((idx) => (idx > action.index ? idx - 1 : idx))
        : [];
      return { ...state, items, currentIndex, shuffleOrder };
    }

    case "REORDER": {
      const { fromIndex, toIndex } = action;
      if (
        fromIndex === toIndex ||
        fromIndex < 0 ||
        toIndex < 0 ||
        fromIndex >= state.items.length ||
        toIndex >= state.items.length
      ) {
        return state;
      }
      const items = [...state.items];
      const [moved] = items.splice(fromIndex, 1);
      if (moved) items.splice(toIndex, 0, moved);

      let currentIndex = state.currentIndex;
      if (currentIndex === fromIndex) currentIndex = toIndex;
      else if (fromIndex < currentIndex && toIndex >= currentIndex) currentIndex -= 1;
      else if (fromIndex > currentIndex && toIndex <= currentIndex) currentIndex += 1;

      return {
        ...state,
        items,
        currentIndex,
        shuffleOrder: state.shuffle ? buildShuffleOrder(items.length, currentIndex) : [],
      };
    }

    case "CLEAR":
      return { ...INITIAL_QUEUE_STATE, repeat: state.repeat, shuffle: state.shuffle };

    case "NEXT": {
      const nextIndex = getNextIndex(state);
      if (nextIndex < 0) return state;
      return { ...state, currentIndex: nextIndex };
    }

    case "PREVIOUS": {
      const prevIndex = getPreviousIndex(state);
      if (prevIndex < 0) return state;
      return { ...state, currentIndex: prevIndex };
    }

    case "JUMP_TO": {
      if (action.index < 0 || action.index >= state.items.length) return state;
      return { ...state, currentIndex: action.index };
    }

    case "TOGGLE_SHUFFLE": {
      const shuffle = !state.shuffle;
      return {
        ...state,
        shuffle,
        shuffleOrder: shuffle ? buildShuffleOrder(state.items.length, state.currentIndex, action.rng) : [],
      };
    }

    case "CYCLE_REPEAT": {
      const nextRepeat: Record<RepeatMode, RepeatMode> = {
        off: "all",
        all: "one",
        one: "off",
      };
      return { ...state, repeat: nextRepeat[state.repeat] };
    }
  }
}
