import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { resetDataset, uploadCsv } from "../api";
import { useUi } from "../store";

export function Shell() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [notice, setNotice] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const clearSelected = useUi((state) => state.clearSelected);
  const refresh = async () => {
    clearSelected();
    await queryClient.invalidateQueries();
    navigate("/records");
  };
  const upload = useMutation({
    mutationFn: uploadCsv,
    onSuccess: async (result) => {
      setNotice({ tone: "ok", text: `Loaded ${result.loaded} invoices.` });
      await refresh();
    },
    onError: (error: Error) => setNotice({ tone: "error", text: error.message }),
  });
  const reset = useMutation({
    mutationFn: resetDataset,
    onSuccess: async (result) => {
      setNotice({ tone: "ok", text: `Sample dataset restored (${result.loaded} invoices).` });
      await refresh();
    },
    onError: (error: Error) => setNotice({ tone: "error", text: error.message }),
  });

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">Rx</span>
          <div>
            <strong>Data Quality Analyst</strong>
            <small>Invoice rules, evidence, and approved corrections</small>
          </div>
        </div>
        <div className="top-actions">
          <button type="button" onClick={() => reset.mutate()} disabled={reset.isPending}>
            Reload sample
          </button>
          <label className="upload">
            Upload CSV +
            <input
              type="file"
              accept=".csv,text/csv"
              hidden
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (file) upload.mutate(file);
                event.target.value = "";
              }}
            />
          </label>
        </div>
      </header>
      <div className="frame">
        <nav>
          <NavLink to="/" end>Dashboard</NavLink>
          <NavLink to="/records">Invoice records</NavLink>
          <NavLink to="/workspace">AI workspace</NavLink>
        </nav>
        <main>
          {notice && <div className={`banner ${notice.tone}`}>{notice.text}</div>}
          <Outlet />
        </main>
      </div>
    </div>
  );
}
