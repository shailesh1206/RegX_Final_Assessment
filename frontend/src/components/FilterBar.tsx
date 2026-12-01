import { useQuery } from "@tanstack/react-query";
import { getRecords } from "../api";
import { useUi } from "../store";
import type { Filters } from "../types";

const empty = { status: "all", currency: "", rule: "", payment: "", q: "" };

export function FilterBar() {
  const filters = useUi((state) => state.filters);
  const setFilters = useUi((state) => state.setFilters);
  const replaceFilters = useUi((state) => state.replaceFilters);
  const facets = useQuery({
    queryKey: ["facets"],
    queryFn: () => getRecords(empty, 1, "record_id", "asc"),
  });
  const options = facets.data?.facets;

  return (
    <div className="filters">
      <label>
        Status
        <select value={filters.status} onChange={(event) => setFilters({ status: event.target.value })}>
          <option value="all">All</option>
          <option value="valid">Valid</option>
          <option value="invalid">Invalid</option>
          <option value="warning">Security warning</option>
        </select>
      </label>
      <label>
        Currency
        <select value={filters.currency} onChange={(event) => setFilters({ currency: event.target.value })}>
          <option value="">All</option>
          {(options?.currencies ?? []).map((currency) => (
            <option key={currency} value={currency}>{currency}</option>
          ))}
        </select>
      </label>
      <label>
        Error category
        <select value={filters.rule} onChange={(event) => setFilters({ rule: event.target.value })}>
          <option value="">All</option>
          {(options?.rules ?? []).map((rule) => (
            <option key={rule} value={rule}>{rule}</option>
          ))}
        </select>
      </label>
      <label>
        Payment
        <select value={filters.payment} onChange={(event) => setFilters({ payment: event.target.value })}>
          <option value="">All</option>
          {(options?.payments ?? []).map((payment) => (
            <option key={payment} value={payment}>{payment}</option>
          ))}
        </select>
      </label>
      <label>
        Search
        <input
          value={filters.q}
          placeholder="Record, invoice, customer"
          onChange={(event) => setFilters({ q: event.target.value })}
        />
      </label>
      <button type="button" className="ghost" onClick={() => replaceFilters({} as Partial<Filters>)}>
        Clear
      </button>
    </div>
  );
}
