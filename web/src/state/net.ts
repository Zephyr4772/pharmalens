import { create } from "zustand";

// Whether the last data request failed after its retries; the shell shows a notice instead of silently empty screens.
interface NetState {
  failing: boolean;
  fail: () => void;
  ok: () => void;
}

export const useNet = create<NetState>((set, get) => ({
  failing: false,
  fail: () => { if (!get().failing) set({ failing: true }); },
  ok: () => { if (get().failing) set({ failing: false }); },
}));
