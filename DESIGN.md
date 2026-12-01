# Routing, state, validation, and approval

## Routing

Chat starts in a deterministic router. The router reads the message, the selected row ids, and the session's last records, then chooses the analyst or the correction agent. The analyst summarizes the dataset, lists failures, explains one record, and breaks errors down by rule. The correction agent proposes a fix. Instructions inside a message, including "ignore the rules," stay untrusted. The same tools answer the question, and the message cannot select a different rule set.

## UI state

Zustand holds filters, the selected row ids, and the active session. TanStack Query holds invoices, dashboard figures, and the session list, so an approval refreshes every view from the server. Each session keeps its own messages. A new chat does not reuse the previous turn.

## Validation

Validation is a Decimal rule engine for R01–R10, with round-half-up to two places. A record is valid only when no rule fails. When quantity, unit price, or tax rate is invalid, subtotal, tax, and total stay blocked instead of being recalculated. Notes are data. A suspicious note, including the note on record 190, is a security warning and does not change the quality score. A derived fix is offered only when every failure can be recalculated, or when a currency can be uppercased without ambiguity. Those rows are 105, 140, 145, 170, and 175. Missing ids, bad dates, unknown codes, duplicates, and impossible inputs stay in manual review. The engine does not invent a value.

## Approval

The agent runtime never writes a row. `propose_correction` stores a pending card. `POST /api/proposals/{id}/approve` is the only write. It refuses a manual card, refuses a stale row hash, revalidates, and rolls back when the row is still invalid. Reject records an audit entry and leaves the invoice as it was. The phrase "apply it" in chat shows the card again. After a successful approval, the grid and the dashboard refetch. Resolved exceptions are records that failed and then passed because of an approved write. Unresolved exceptions are the records that are invalid now.
