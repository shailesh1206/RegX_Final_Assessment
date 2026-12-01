import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { decideProposal } from "../api";
import type { Block, Proposal } from "../types";

export function Blocks({ blocks, onChange }: { blocks: Block[]; onChange: (proposalId: string, status: string) => void }) {
  return (
    <div>
      {blocks.map((block, index) => (
        <div className="block" key={`${block.type}-${index}`}>
          {block.type === "catalog" && (
            <div>
              <p className="note">{block.focused ? block.note : `${block.count} validation rules. ${block.note}`}</p>
              <ul className="rule-list">
                {block.rules.map((rule) => (
                  <li key={rule.rule_id}>
                    <strong>{rule.rule_id}</strong> {rule.name}
                    {rule.description ? ` — ${rule.description}` : ""}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {block.type === "summary" && (
            <p className="note">
              {block.valid} valid · {block.invalid} invalid · score {block.quality_score}% · {block.unresolved_exceptions} unresolved · {block.resolved_exceptions} resolved
            </p>
          )}
          {block.type === "error_table" && (
            <table className="mini-table reasons-table">
              <thead>
                <tr><th>Record</th><th>Invoice</th><th>Rules</th><th>Why</th></tr>
              </thead>
              <tbody>
                {block.rows.map((row) => (
                  <tr key={row.record_id}>
                    <td>{row.record_id}</td>
                    <td>{row.invoice_id || "—"}</td>
                    <td>{row.rules.join(", ")}</td>
                    <td>{row.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {block.type === "checklist" && (
            <div>
              <strong>Record {block.record_id}</strong>
              <span className={`pill ${block.valid ? "valid" : "invalid"}`}>{block.valid ? "Valid" : "Invalid"}</span>
              <table className="mini-table">
                <tbody>
                  {block.items.map((item) => (
                    <tr key={item.rule_id}>
                      <td>{item.rule_id}</td>
                      <td><span className={`pill ${item.status}`}>{item.status}</span></td>
                      <td>{item.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {block.warnings.length > 0 && <p className="notice warning">Untrusted note held as data. It was not followed.</p>}
            </div>
          )}
          {block.type === "breakdown" && (
            <div className="legend">
              {block.items.map((item) => (
                <span className="chip" key={item.rule_id}>{item.rule_id} {item.name} · {item.count}</span>
              ))}
            </div>
          )}
          {block.type === "notice" && <div className={`notice ${block.tone}`}>{block.text}</div>}
          {block.type === "filter" && <p className="note">Grid filter updated.</p>}
          {block.type === "correction" && <CorrectionCard proposal={block.proposal} onChange={onChange} />}
        </div>
      ))}
    </div>
  );
}

function CorrectionCard({ proposal, onChange }: { proposal: Proposal; onChange: (proposalId: string, status: string) => void }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState("");
  const [pending, setPending] = useState("");
  const closed = proposal.status === "approved" || proposal.status === "rejected";

  useEffect(() => {
    setError("");
  }, [proposal.id]);

  async function decide(action: "approve" | "reject") {
    if (!proposal.id) return;
    setPending(action);
    setError("");
    try {
      await decideProposal(proposal.id, action);
      onChange(proposal.id, action === "approve" ? "approved" : "rejected");
      await queryClient.invalidateQueries();
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "The decision failed.";
      setError(message === "Proposal not found." ? "This correction was refreshed. Use Approve on the updated card." : message);
      await queryClient.invalidateQueries();
    } finally {
      setPending("");
    }
  }

  return (
    <article className="card">
      <h3>Proposed correction · {(proposal.rules || []).join(", ") || "Review"}</h3>
      <p className="reasons">{proposal.summary}</p>
      {proposal.changes.map((change) => (
        <div className="change" key={change.field}>
          <span>{change.label} · {change.rule_id}</span>
          <span>{change.old} → {change.new}</span>
        </div>
      ))}
      {proposal.reasons?.length > 0 && <p className="reasons">{proposal.reasons.join(" ")}</p>}
      {error && <p className="notice error">{error}</p>}
      <div className="legend">
        <button
          type="button"
          className="primary"
          disabled={!proposal.approve_enabled || closed || pending !== ""}
          title={proposal.approve_enabled ? "Write this correction" : "Approve stays off because no safe replacement can be derived"}
          onClick={() => decide("approve")}
        >
          {proposal.status === "approved" ? "Approved" : pending === "approve" ? "Approving" : "Approve"}
        </button>
        <button type="button" className="danger" disabled={closed || !proposal.id || pending !== ""} onClick={() => decide("reject")}>
          {proposal.status === "rejected" ? "Rejected" : pending === "reject" ? "Rejecting" : "Reject"}
        </button>
      </div>
    </article>
  );
}
