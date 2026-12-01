import { useQuery } from "@tanstack/react-query";
import { getRecords } from "../api";

const unfiltered = { status: "all", currency: "", rule: "", payment: "", q: "" };

export function useDatasetSize() {
  return useQuery({
    queryKey: ["facets"],
    queryFn: () => getRecords(unfiltered, 1, "record_id", "asc"),
  });
}

export function EmptyDataset() {
  return (
    <section className="empty-dataset">
      <h2>Upload a dataset</h2>
      <p>No invoices are loaded yet. Upload a CSV to see the quality score, validation results, and charts.</p>
      <p>Use <strong>Upload CSV</strong> in the header, or <strong>Reload sample</strong> for the supplied 100 invoices.</p>
    </section>
  );
}
