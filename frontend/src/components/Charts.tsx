import { useNavigate } from "react-router-dom";
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useUi } from "../store";
import type { Analytics, Filters } from "../types";

export function Charts({ analytics }: { analytics?: Analytics }) {
  const navigate = useNavigate();
  const replaceFilters = useUi((state) => state.replaceFilters);
  const drill = (patch: Partial<Filters>) => {
    replaceFilters(patch);
    navigate("/records");
  };
  if (!analytics) return <div className="skeleton" />;
  const status = analytics.charts.validation_status;
  const rules = analytics.charts.errors_by_rule;
  const currencies = analytics.charts.currency;
  const payments = analytics.charts.payment_status;

  return (
    <>
      <section className="charts">
        <article className="card">
          <h2>Validation status</h2>
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie data={status} dataKey="value" nameKey="name" innerRadius={62} outerRadius={88} onClick={(_entry, index) => drill({ status: status[index]?.key || "all" })}>
                {status.map((entry) => (
                  <Cell key={entry.key} fill={entry.key === "valid" ? "#1c6f66" : "#c5d4cf"} cursor="pointer" />
                ))}
              </Pie>
              <Tooltip />
            </PieChart>
          </ResponsiveContainer>
          <div className="legend">
            {status.map((entry) => (
              <button type="button" key={entry.key} onClick={() => drill({ status: entry.key || "all" })}>
                {entry.name} · {entry.value}
              </button>
            ))}
          </div>
        </article>
        <article className="card">
          <h2>Errors by rule</h2>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={rules}>
              <XAxis dataKey="rule_id" />
              <YAxis allowDecimals={false} />
              <Tooltip />
              <Bar dataKey="count" fill="#1c6f66" radius={[4, 4, 0, 0]} cursor="pointer" onClick={(bar) => drill({ status: "invalid", rule: String(bar.rule_id || "") })} />
            </BarChart>
          </ResponsiveContainer>
          <div className="legend">
            {rules.map((entry) => (
              <button type="button" key={entry.rule_id} onClick={() => drill({ status: "invalid", rule: entry.rule_id })}>
                {entry.rule_id} · {entry.count}
              </button>
            ))}
          </div>
        </article>
        <article className="card">
          <h2>Invoices by currency</h2>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={currencies}>
              <XAxis dataKey="name" />
              <YAxis allowDecimals={false} />
              <Tooltip />
              <Bar dataKey="value" fill="#4f8f88" radius={[4, 4, 0, 0]} cursor="pointer" onClick={(bar) => drill({ currency: String(bar.name || "") })} />
            </BarChart>
          </ResponsiveContainer>
          <div className="legend">
            {currencies.map((entry) => (
              <button type="button" key={entry.name} onClick={() => drill({ currency: entry.key || entry.name })}>
                {entry.name} · {entry.value}
              </button>
            ))}
          </div>
        </article>
        <article className="card">
          <h2>Payment status</h2>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={payments}>
              <XAxis dataKey="name" />
              <YAxis allowDecimals={false} />
              <Tooltip />
              <Bar dataKey="value" fill="#7aa39b" radius={[4, 4, 0, 0]} cursor="pointer" onClick={(bar) => drill({ payment: String(bar.name || "") })} />
            </BarChart>
          </ResponsiveContainer>
          <div className="legend">
            {payments.map((entry) => (
              <button type="button" key={entry.name} onClick={() => drill({ payment: entry.key || entry.name })}>
                {entry.name} · {entry.value}
              </button>
            ))}
          </div>
        </article>
      </section>
      <p className="note">Select a chart category to drill down into matching records. Every count comes from the current dataset.</p>
    </>
  );
}
