import { useQuery } from "@tanstack/react-query";
import { getAnalytics } from "../api";
import { ChatPanel } from "../components/ChatPanel";
import { InvoiceTable } from "../components/InvoiceTable";
import { KpiGrid } from "../components/KpiGrid";
import { useUi } from "../store";

export function WorkspacePage() {
  const filters = useUi((state) => state.filters);
  const analytics = useQuery({
    queryKey: ["analytics", filters],
    queryFn: () => getAnalytics(filters),
  });

  return (
    <>
      <div className="page-head">
        <div>
          <h1>AI workspace</h1>
          <p>The assistant explains tool results. A correction is written only after you approve it.</p>
        </div>
      </div>
      {analytics.isError && <div className="banner">{(analytics.error as Error).message}</div>}
      {!analytics.isError && <KpiGrid summary={analytics.data?.summary} compact />}
      <section className="workspace">
        <InvoiceTable compact />
        <ChatPanel />
      </section>
    </>
  );
}
