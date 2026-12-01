import { EmptyDataset, useDatasetSize } from "../components/EmptyDataset";
import { FilterBar } from "../components/FilterBar";
import { InvoiceTable } from "../components/InvoiceTable";

export function RecordsPage() {
  const dataset = useDatasetSize();
  return (
    <>
      <div className="page-head">
        <div>
          <h1>Invoice records</h1>
          <p>Sort, filter, and select rows. A selected row is sent with the next chat question.</p>
        </div>
      </div>
      {dataset.isLoading && <div className="skeleton" />}
      {dataset.isSuccess && dataset.data.total === 0 && <EmptyDataset />}
      {dataset.isSuccess && dataset.data.total > 0 && (
        <>
          <FilterBar />
          <InvoiceTable />
        </>
      )}
    </>
  );
}
