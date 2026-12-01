import { useQuery } from "@tanstack/react-query";
import { getAnalytics } from "../api";
import { Charts } from "../components/Charts";
import { EmptyDataset, useDatasetSize } from "../components/EmptyDataset";
import { FilterBar } from "../components/FilterBar";
import { KpiGrid } from "../components/KpiGrid";
import { useUi } from "../store";

export function DashboardPage() {
  const filters = useUi((state) => state.filters);
  const dataset = useDatasetSize();
  const analytics = useQuery({
    queryKey: ["analytics", filters],
    queryFn: () => getAnalytics(filters),
  });
  const noDataset = dataset.data?.total === 0;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Data quality overview</h1>
          <p>
            {dataset.isSuccess && noDataset
              ? "Quality scores and charts appear after a dataset is loaded."
              : "Filters apply to the cards and the charts. A chart selection opens the matching invoices."}
          </p>
        </div>
      </div>
      {analytics.isError && <div className="banner">{(analytics.error as Error).message}</div>}
      {dataset.isLoading && <div className="skeleton" />}
      {dataset.isSuccess && noDataset && <EmptyDataset />}
      {dataset.isSuccess && analytics.data && !noDataset && (
        <>
          <FilterBar />
          <KpiGrid summary={analytics.data.summary} />
          <Charts analytics={analytics.data} />
        </>
      )}
    </>
  );
}
