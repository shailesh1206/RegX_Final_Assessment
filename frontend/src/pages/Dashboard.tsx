import { useQuery } from "@tanstack/react-query";
import { getAnalytics } from "../api";
import { Charts } from "../components/Charts";
import { FilterBar } from "../components/FilterBar";
import { KpiGrid } from "../components/KpiGrid";
import { useUi } from "../store";

export function DashboardPage() {
  const filters = useUi((state) => state.filters);
  const analytics = useQuery({
    queryKey: ["analytics", filters],
    queryFn: () => getAnalytics(filters),
  });

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Data quality overview</h1>
          <p>Filters apply to the cards and the charts. A chart selection opens the matching invoices.</p>
        </div>
      </div>
      <FilterBar />
      {analytics.isError && <div className="banner">{(analytics.error as Error).message}</div>}
      {analytics.isLoading && <div className="skeleton" />}
      {analytics.data && (
        <>
          <KpiGrid summary={analytics.data.summary} />
          <Charts analytics={analytics.data} />
        </>
      )}
      {analytics.data && analytics.data.summary.total === 0 && <div className="empty">Upload a CSV to see quality metrics.</div>}
    </>
  );
}
