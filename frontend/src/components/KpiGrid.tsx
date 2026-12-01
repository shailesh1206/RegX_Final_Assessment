import type { Summary } from "../types";

const cards: { key: keyof Summary; label: string; suffix?: string }[] = [
  { key: "total", label: "Total records" },
  { key: "valid", label: "Valid records" },
  { key: "invalid", label: "Invalid records" },
  { key: "quality_score", label: "Quality score", suffix: "%" },
  { key: "resolved_exceptions", label: "Resolved exceptions" },
  { key: "unresolved_exceptions", label: "Unresolved exceptions" },
];

export function KpiGrid({ summary, compact = false }: { summary?: Summary; compact?: boolean }) {
  const visible = compact ? cards.slice(0, 3) : cards;
  if (!summary) return <div className="skeleton" />;
  return (
    <>
      <section className="kpis" style={compact ? { gridTemplateColumns: "repeat(3, minmax(0, 1fr))" } : undefined}>
        {visible.map((card) => (
          <article className="kpi" key={card.key}>
            <span>{card.label}</span>
            <strong>
              {summary[card.key]}
              {card.suffix ?? ""}
            </strong>
          </article>
        ))}
      </section>
      {!compact && (
        <p className="note">
          Security warnings: {summary.security_warnings}. They stay out of the valid and invalid counts, so they do not change the quality score.
          Resolved exceptions are records that failed and then passed after an approved write.
        </p>
      )}
    </>
  );
}
