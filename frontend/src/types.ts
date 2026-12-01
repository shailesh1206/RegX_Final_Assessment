export type Filters = {
  status: string;
  currency: string;
  rule: string;
  payment: string;
  q: string;
};

export type Invoice = {
  uid: number;
  record_id: string;
  invoice_id: string;
  customer_id: string;
  invoice_date: string;
  due_date: string;
  currency: string;
  quantity: string;
  unit_price: string;
  tax_rate: string;
  subtotal: string;
  tax_amount: string;
  total_amount: string;
  payment_status: string;
  notes: string;
  valid: boolean;
  failed_rules: string[];
  security_warnings: string[];
  status: "valid" | "invalid" | "warning";
};

export type RecordPage = {
  items: Invoice[];
  total: number;
  page: number;
  page_size: number;
  facets: { currencies: string[]; payments: string[]; rules: string[] };
};

export type Summary = {
  total: number;
  valid: number;
  invalid: number;
  quality_score: number;
  resolved_exceptions: number;
  unresolved_exceptions: number;
  security_warnings: number;
};

export type ChartPoint = { name: string; value?: number; count?: number; key?: string; rule_id?: string };

export type Analytics = {
  summary: Summary;
  charts: {
    validation_status: ChartPoint[];
    errors_by_rule: ChartPoint[];
    currency: ChartPoint[];
    payment_status: ChartPoint[];
  };
};

export type Change = {
  field: string;
  label: string;
  old: string;
  new: string;
  rule_id: string;
};

export type Proposal = {
  id?: string;
  uid?: number;
  record_id: string;
  invoice_id?: string;
  mode: "auto" | "manual" | "none";
  status: string;
  approve_enabled: boolean;
  rules: string[];
  changes: Change[];
  reasons: string[];
  summary: string;
  security_warnings?: string[];
};

export type Block =
  | ({ type: "summary" } & Summary)
  | { type: "error_table"; rows: { uid?: number; record_id: string; invoice_id?: string; rules: string[]; detail: string }[] }
  | { type: "checklist"; uid?: number; record_id: string; invoice_id?: string; valid: boolean; warnings: string[]; items: { rule_id: string; status: string; message: string }[] }
  | { type: "breakdown"; items: { rule_id: string; name: string; count: number }[] }
  | { type: "catalog"; count: number; note: string; focused?: boolean; rules: { rule_id: string; name: string; description?: string }[] }
  | { type: "correction"; proposal: Proposal }
  | { type: "filter"; filters: Partial<Filters> }
  | { type: "notice"; tone: "info" | "warning" | "error"; text: string };

export type ToolTrace = {
  tool: string;
  state: "running" | "done" | "error";
  preview?: Record<string, unknown>;
  message?: string;
};

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  blocks: Block[];
  tools: ToolTrace[];
  agent?: string;
  error?: string;
};

export type Session = {
  id: string;
  title: string;
  status?: "valid" | "invalid" | "neutral";
  detail?: string;
  created_at: string;
};
