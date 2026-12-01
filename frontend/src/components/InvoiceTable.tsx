import { useEffect, useState } from "react";
import { createColumnHelper, flexRender, getCoreRowModel, useReactTable, type SortingState } from "@tanstack/react-table";
import { useQuery } from "@tanstack/react-query";
import { getRecords } from "../api";
import { useUi } from "../store";
import type { Invoice } from "../types";

const column = createColumnHelper<Invoice>();

function selectionOf(row: Invoice) {
  return {
    uid: row.uid,
    record_id: row.record_id,
    invoice_id: row.invoice_id,
    status: row.status,
  };
}

export function InvoiceTable({ compact = false }: { compact?: boolean }) {
  const filters = useUi((state) => state.filters);
  const selected = useUi((state) => state.selected);
  const toggleSelected = useUi((state) => state.toggleSelected);
  const [page, setPage] = useState(1);
  const [sorting, setSorting] = useState<SortingState>([{ id: "record_id", desc: false }]);
  const sort = sorting[0]?.id ?? "record_id";
  const direction = sorting[0]?.desc ? "desc" : "asc";

  useEffect(() => setPage(1), [filters]);

  const query = useQuery({
    queryKey: ["records", filters, page, sort, direction],
    queryFn: () => getRecords(filters, page, sort, direction),
  });

  const columns = [
    column.display({
      id: "select",
      header: "",
      cell: (info) => (
        <input
          type="checkbox"
          checked={selected.some((item) => item.uid === info.row.original.uid)}
          onChange={() => toggleSelected(selectionOf(info.row.original))}
          aria-label={`Select record ${info.row.original.record_id}`}
        />
      ),
    }),
    column.accessor("record_id", { header: "Record" }),
    column.accessor("invoice_id", { header: "Invoice" }),
    column.accessor("total_amount", { header: "Total" }),
    column.accessor("currency", { header: "Currency" }),
    ...(compact
      ? []
      : [
          column.accessor("customer_id", { header: "Customer" }),
          column.accessor("payment_status", { header: "Payment", cell: (info) => info.getValue() || "(blank)" }),
        ]),
    column.accessor("status", {
      header: "Status",
      cell: (info) => <span className={`pill ${info.getValue()}`}>{info.getValue()}</span>,
    }),
    column.display({
      id: "rules",
      header: "Rules",
      cell: (info) => info.row.original.failed_rules.join(", ") || (info.row.original.security_warnings.length ? "R10" : "—"),
    }),
  ];

  const table = useReactTable({
    data: query.data?.items ?? [],
    columns,
    state: { sorting },
    manualSorting: true,
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
  });

  if (query.isLoading) return <div className="skeleton" />;
  if (query.isError) return <div className="banner">{(query.error as Error).message}</div>;

  const total = query.data?.total ?? 0;
  const start = total === 0 ? 0 : (page - 1) * 8 + 1;
  const end = Math.min(page * 8, total);

  return (
    <section className="card table-card">
      <div className="chat-head">
        <h2>Invoice records</h2>
        <span className="note">{selected.length ? `${selected.length} selected as chat context` : "Select rows to use them in chat"}</span>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((header) => (
                  <th key={header.id}>
                    {header.column.getCanSort() && header.id !== "select" && header.id !== "rules" ? (
                      <button type="button" onClick={header.column.getToggleSortingHandler()}>
                        {flexRender(header.column.columnDef.header, header.getContext())}
                        {header.column.getIsSorted() === "asc" ? " ↑" : header.column.getIsSorted() === "desc" ? " ↓" : ""}
                      </button>
                    ) : (
                      flexRender(header.column.columnDef.header, header.getContext())
                    )}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.length === 0 && (
              <tr>
                <td colSpan={columns.length}>No invoices match these filters.</td>
              </tr>
            )}
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id} className={selected.some((item) => item.uid === row.original.uid) ? "selected" : ""} onClick={() => toggleSelected(selectionOf(row.original))}>
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} onClick={(event) => cell.column.id === "select" && event.stopPropagation()}>
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="pager">
        <span>Showing {start}–{end} of {total}</span>
        <span>
          <button type="button" className="ghost" disabled={page === 1} onClick={() => setPage((current) => current - 1)}>Previous</button>
          <button type="button" className="ghost" disabled={end >= total} onClick={() => setPage((current) => current + 1)}>Next</button>
        </span>
      </div>
    </section>
  );
}
