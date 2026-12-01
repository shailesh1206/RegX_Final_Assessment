import { create } from "zustand";
import type { Filters } from "./types";

const emptyFilters: Filters = { status: "all", currency: "", rule: "", payment: "", q: "" };

export type SelectedRecord = {
  uid: number;
  record_id: string;
  invoice_id: string;
  status: string;
};

type UiState = {
  filters: Filters;
  setFilters: (patch: Partial<Filters>) => void;
  replaceFilters: (patch: Partial<Filters>) => void;
  selected: SelectedRecord[];
  toggleSelected: (record: SelectedRecord) => void;
  clearSelected: () => void;
  sessionId: string | null;
  setSessionId: (sessionId: string | null) => void;
};

export const useUi = create<UiState>((set) => ({
  filters: emptyFilters,
  setFilters: (patch) => set((state) => ({ filters: { ...state.filters, ...patch } })),
  replaceFilters: (patch) => set({ filters: { ...emptyFilters, ...patch } }),
  selected: [],
  toggleSelected: (record) =>
    set((state) => ({
      selected: state.selected.some((item) => item.uid === record.uid)
        ? state.selected.filter((item) => item.uid !== record.uid)
        : [...state.selected, record],
    })),
  clearSelected: () => set({ selected: [] }),
  sessionId: null,
  setSessionId: (sessionId) => set({ sessionId }),
}));
