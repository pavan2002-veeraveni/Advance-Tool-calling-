import React, { useEffect, useMemo, useState } from "react";
import { api } from "./api/client";

type Tab = "runs" | "plan" | "trace" | "tools" | "metrics";
type TraceFilter = "all" | "tools" | "approvals" | "limits" | "errors";

const PRESET_SCENARIOS = [
  { label: "Gold Refund (CUST-1001)", goal: "Process refund for customer CUST-1001", dryRun: true },
  { label: "Standard Refund (CUST-2002)", goal: "Process refund for customer CUST-2002", dryRun: true },
  { label: "Transient Retry (2x 503)", goal: "Process refund for CUST-1001 transient", dryRun: false },
  { label: "Timeout Guardrail (1s cap)", goal: "Process refund for CUST-2002 timeout", dryRun: false },
  { label: "Corrupt Output Quarantine", goal: "Process refund for CUST-1001 corrupt", dryRun: false },
  { label: "Step Limit Exceeded", goal: "Run too many steps", dryRun: false },
];

function statusBadgeClass(status: string): string {
  switch (status) {
    case "succeeded":
    case "approved":
    case "ok":
    case "allowed":
      return "badge badge-success";
    case "awaiting_approval":
    case "blocked":
    case "skipped_dry_run":
    case "retrying":
      return "badge badge-warning";
    case "failed":
    case "denied":
    case "rejected":
    case "throttled":
      return "badge badge-danger";
    case "replayed":
      return "badge badge-primary";
    case "ready":
    case "running":
    case "planned":
      return "badge badge-info";
    default:
      return "badge badge-neutral";
  }
}

function eventTone(eventType: string, status: string): string {
  if (status === "failed" || status === "rejected" || status === "throttled") return "tone-danger";
  if (eventType === "tool_retry" || eventType === "approval_check" || eventType === "dry_run_skip") return "tone-warning";
  if (eventType === "approval_decision" || eventType === "idempotency_hit") return "tone-primary";
  if (eventType === "tool_call") return "tone-success";
  return "tone-info";
}

function formatLabel(value: string): string {
  return value.replace(/_/g, " ");
}

function BrandIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
      <path d="m9 12 2 2 4-4" />
    </svg>
  );
}

function TabIcon({ tab }: { tab: Tab }) {
  const props = {
    width: 15,
    height: 15,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 2,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
  };
  switch (tab) {
    case "runs":
      return <svg {...props}><polygon points="5 3 19 12 5 21 5 3" /></svg>;
    case "plan":
      return <svg {...props}><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /><path d="M10 6h4M17 10v4" /></svg>;
    case "trace":
      return <svg {...props}><path d="M3 12h4l3-9 4 18 3-9h4" /></svg>;
    case "tools":
      return <svg {...props}><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" /></svg>;
    case "metrics":
      return <svg {...props}><line x1="18" y1="20" x2="18" y2="10" /><line x1="12" y1="20" x2="12" y2="4" /><line x1="6" y1="20" x2="6" y2="14" /></svg>;
  }
}

export default function App() {
  const [tab, setTab] = useState<Tab>("runs");
  const [goal, setGoal] = useState("Process refund for customer CUST-1001");
  const [dryRun, setDryRun] = useState(true);
  const [idemKey, setIdemKey] = useState("");
  const [runs, setRuns] = useState<any[]>([]);
  const [activeRun, setActiveRun] = useState<any>(null);
  const [trace, setTrace] = useState<any[]>([]);
  const [tools, setTools] = useState<any[]>([]);
  const [metrics, setMetrics] = useState<any>(null);
  const [apiOnline, setApiOnline] = useState<boolean>(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [traceFilter, setTraceFilter] = useState<TraceFilter>("all");
  const [showRawTrace, setShowRawTrace] = useState<boolean>(false);

  const refreshMeta = async () => {
    try {
      const [toolList, metricData, runList] = await Promise.all([
        api.listTools(),
        api.getMetrics(),
        api.listRuns(),
      ]);
      setTools(toolList);
      setMetrics(metricData);
      setRuns(runList);
      setApiOnline(true);
    } catch (err: any) {
      setApiOnline(false);
      setError(err.message || "Failed to connect to backend runtime");
    }
  };

  useEffect(() => {
    refreshMeta();
  }, []);

  const loadRun = async (id: string, preserveError = false) => {
    try {
      const [runData, traceData] = await Promise.all([api.getRun(id), api.getTrace(id)]);
      setActiveRun(runData);
      setTrace(traceData);
      await refreshMeta();
    } catch (err: any) {
      if (!preserveError) {
        setError(err.message || "Failed to load run details");
      }
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setBusy("create");
    try {
      const run = await api.createRun(goal, dryRun, idemKey);
      await loadRun(run.id);
      setTab("plan");
      setNotice(
        dryRun
          ? `Dry-run ${run.id} completed safely with ${run.diff?.length || 0} skipped write(s).`
          : `Run ${run.id} planned and ready for execution.`
      );
    } catch (err: any) {
      setError(err.message || "Failed to create run");
    } finally {
      setBusy(null);
    }
  };

  const handleExecute = async () => {
    if (!activeRun) return;
    setError(null);
    setNotice(null);
    setBusy("execute");
    try {
      const updated = await api.executeRun(activeRun.id);
      await loadRun(activeRun.id);
      if (updated.status === "awaiting_approval") {
        setNotice("Execution paused at the approval gate. Review the SHA-256 digest below.");
      } else if (updated.status === "succeeded") {
        setNotice(`Run ${updated.id} completed successfully.`);
      }
    } catch (err: any) {
      setError(err.message || "Execution failed");
      await loadRun(activeRun.id, true);
    } finally {
      setBusy(null);
    }
  };

  const handleApprove = async (stepIndex: number, digest: string) => {
    if (!activeRun) return;
    setError(null);
    setNotice(null);
    setBusy("approve");
    try {
      await api.approveStep(activeRun.id, stepIndex, digest);
      const updated = await api.executeRun(activeRun.id);
      await loadRun(activeRun.id);
      if (updated.status === "succeeded") {
        setNotice(`Step ${stepIndex} approved and executed. Run succeeded.`);
      }
    } catch (err: any) {
      setError(err.message || "Failed to approve and execute step");
      await loadRun(activeRun.id, true);
    } finally {
      setBusy(null);
    }
  };

  const handleReject = async (stepIndex: number, digest: string) => {
    if (!activeRun) return;
    setError(null);
    setNotice(null);
    setBusy("reject");
    try {
      await api.rejectStep(activeRun.id, stepIndex, digest);
      await loadRun(activeRun.id);
      setNotice(`Step ${stepIndex} rejected. Run is permanently denied.`);
    } catch (err: any) {
      setError(err.message || "Failed to reject step");
    } finally {
      setBusy(null);
    }
  };

  const pendingApproval = [...trace]
    .reverse()
    .find((t) => t.event_type === "approval_check" && t.status === "blocked");

  const executionsByStep = useMemo(() => {
    const map: Record<number, any> = {};
    for (const ex of activeRun?.executions || []) {
      map[ex.step_index] = ex;
    }
    return map;
  }, [activeRun]);

  const filteredTrace = useMemo(() => {
    if (traceFilter === "all") return trace;
    if (traceFilter === "tools") return trace.filter((e) => e.event_type === "tool_call" || e.event_type === "model_plan");
    if (traceFilter === "approvals") return trace.filter((e) => e.event_type.startsWith("approval") || e.event_type === "dry_run_skip");
    if (traceFilter === "limits") return trace.filter((e) => ["rate_limit", "budget_check", "step_limit_check", "idempotency_hit"].includes(e.event_type));
    return trace.filter((e) => e.status === "failed" || e.status === "rejected" || e.event_type === "tool_retry" || e.event_type === "tool_timeout");
  }, [trace, traceFilter]);

  const copyText = (text: string) => {
    navigator.clipboard?.writeText(text).then(
      () => setNotice("Copied to clipboard."),
      () => {}
    );
  };

  const bucketEntries = Object.entries(metrics?.rate_limit_buckets || {}) as [string, any][];

  return (
    <div className="app-shell">
      {/* Top Navigation Header */}
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-icon" aria-hidden="true">
              <BrandIcon />
            </div>
            <div>
              <h1 className="brand-title">Advanced Tools Runtime</h1>
              <p className="brand-subtitle">
                Topic 11 · Contracts, Dry-Run, Approval Gate, Rate Limits &amp; Chained Execution
              </p>
            </div>
          </div>

          <div className="topbar-actions">
            <span className={`status-indicator ${apiOnline ? "online" : "offline"}`}>
              <span className="status-dot" />
              {apiOnline ? "API Online" : "API Offline"}
            </span>
            <button className="btn btn-secondary btn-sm" onClick={refreshMeta} disabled={busy !== null}>
              Refresh
            </button>
          </div>
        </div>

        <nav className="tabs-bar" aria-label="Primary navigation">
          {(
            [
              { id: "runs", label: "Runs", count: runs.length },
              { id: "plan", label: "Plan & Approval", count: activeRun?.step_count },
              { id: "trace", label: "Trace", count: trace.length },
              { id: "tools", label: "Tool Contracts", count: tools.length },
              { id: "metrics", label: "Metrics", count: undefined },
            ] as { id: Tab; label: string; count?: number }[]
          ).map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`tab-btn ${tab === t.id ? "active" : ""}`}
            >
              <TabIcon tab={t.id} />
              <span>{t.label}</span>
              {typeof t.count === "number" && <span className="tab-count">{t.count}</span>}
            </button>
          ))}
        </nav>
      </header>

      {/* Main Content */}
      <main className="workspace">
        {error && (
          <div className="alert alert-error" role="alert">
            <div className="alert-content">
              <strong>Error:</strong>
              <span>{error}</span>
            </div>
            <button className="alert-dismiss" onClick={() => setError(null)} aria-label="Dismiss error">
              ×
            </button>
          </div>
        )}

        {notice && (
          <div className="alert alert-success" role="status">
            <div className="alert-content">
              <span>{notice}</span>
            </div>
            <button className="alert-dismiss" onClick={() => setNotice(null)} aria-label="Dismiss notice">
              ×
            </button>
          </div>
        )}

        {/* Global KPI Strip */}
        <section className="kpi-grid" aria-label="Runtime summary metrics">
          <div className="kpi-card">
            <div className="kpi-label">Total Runs</div>
            <div className="kpi-value accent-primary">{metrics?.total_runs ?? "—"}</div>
            <div className="kpi-hint">Persisted workflows</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Tool Calls</div>
            <div className="kpi-value accent-success">{metrics?.tool_calls ?? "—"}</div>
            <div className="kpi-hint">Validated executions</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Retries</div>
            <div className="kpi-value accent-warning">{metrics?.retries ?? "—"}</div>
            <div className="kpi-hint">Exponential backoff</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Throttles</div>
            <div className="kpi-value accent-warning">{metrics?.throttles ?? "—"}</div>
            <div className="kpi-hint">Token-bucket 429s</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Failures</div>
            <div className="kpi-value accent-danger">{metrics?.failures ?? "—"}</div>
            <div className="kpi-hint">Timeouts &amp; errors</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Avg Latency</div>
            <div className="kpi-value">{metrics ? `${metrics.avg_tool_latency_ms}ms` : "—"}</div>
            <div className="kpi-hint">Per tool call</div>
          </div>
        </section>

        {/* ===================== TAB 1: RUNS ===================== */}
        {tab === "runs" && (
          <div className="two-col">
            <section className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Create &amp; Plan a Run</h2>
                  <p className="card-subtitle">
                    Launches a validated 3-step dependent chain: lookup → quote → refund credit
                  </p>
                </div>
              </div>
              <div className="card-body">
                <form onSubmit={handleSubmit} className="form-stack">
                  <div className="presets-wrap">
                    <span className="field-label">
                      Quick Scenarios
                      <span className="field-hint">Click to load</span>
                    </span>
                    <div className="presets-list">
                      {PRESET_SCENARIOS.map((preset) => (
                        <button
                          key={preset.label}
                          type="button"
                          className={`chip-btn ${goal === preset.goal && dryRun === preset.dryRun ? "active" : ""}`}
                          onClick={() => {
                            setGoal(preset.goal);
                            setDryRun(preset.dryRun);
                            setError(null);
                          }}
                        >
                          {preset.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="field">
                    <label htmlFor="goal-input" className="field-label">
                      Goal Prompt
                      <span className="field-hint">{goal.length}/2000 chars</span>
                    </label>
                    <textarea
                      id="goal-input"
                      className="textarea"
                      value={goal}
                      onChange={(e) => setGoal(e.target.value)}
                      placeholder="Describe the refund workflow to execute..."
                      required
                      minLength={3}
                      maxLength={2000}
                    />
                  </div>

                  <div className="field">
                    <label htmlFor="idem-input" className="field-label">
                      Idempotency Key
                      <span className="field-hint">Optional — prevents duplicate writes on replay</span>
                    </label>
                    <input
                      id="idem-input"
                      className="input mono"
                      value={idemKey}
                      onChange={(e) => setIdemKey(e.target.value)}
                      placeholder="e.g. refund-req-2026-001"
                    />
                  </div>

                  <label className={`toggle-row ${dryRun ? "checked" : ""}`}>
                    <div className="toggle-text">
                      <strong>Dry-Run Mode {dryRun ? "(Enabled — Safe)" : "(Disabled — Live Write)"}</strong>
                      <span>
                        {dryRun
                          ? "Executes read-only steps and generates a proposed diff without mutating state."
                          : "Side-effecting steps will pause at the SHA-256 human approval gate."}
                      </span>
                    </div>
                    <span className="switch">
                      <input
                        type="checkbox"
                        checked={dryRun}
                        onChange={(e) => setDryRun(e.target.checked)}
                      />
                      <span className="switch-track" />
                    </span>
                  </label>

                  <button type="submit" className="btn btn-primary btn-block" disabled={busy !== null}>
                    {busy === "create" ? (
                      <>
                        <span className="spinner" /> Planning Run…
                      </>
                    ) : dryRun ? (
                      "Run Dry-Run Preview"
                    ) : (
                      "Create & Plan Live Run"
                    )}
                  </button>
                </form>
              </div>
            </section>

            <section className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Recent Runs</h2>
                  <p className="card-subtitle">Select any run to inspect its chain, diff, or audit trace</p>
                </div>
                <span className="badge badge-neutral">{runs.length} shown</span>
              </div>

              {runs.length === 0 ? (
                <div className="empty-state">
                  <div className="empty-icon">
                    <TabIcon tab="runs" />
                  </div>
                  <h3>No runs yet</h3>
                  <p>Create your first dry-run or live workflow using the form on the left.</p>
                </div>
              ) : (
                <div className="runs-list">
                  {runs.map((r) => (
                    <button
                      key={r.id}
                      type="button"
                      className={`run-item ${activeRun?.id === r.id ? "selected" : ""}`}
                      onClick={async () => {
                        setError(null);
                        await loadRun(r.id);
                        setTab("plan");
                      }}
                    >
                      <div className="run-item-top">
                        <span className="run-item-id">{r.id}</span>
                        <span className={statusBadgeClass(r.status)}>{formatLabel(r.status)}</span>
                      </div>
                      <div className="run-item-goal">{r.goal}</div>
                      <div className="run-item-meta">
                        <span className={`badge ${r.dry_run ? "badge-warning" : "badge-primary"}`}>
                          {r.dry_run ? "DRY RUN" : "LIVE"}
                        </span>
                        <span>{r.step_count} steps</span>
                        <span>{r.tokens_used} tokens</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}

        {/* ===================== TAB 2: PLAN & APPROVAL ===================== */}
        {tab === "plan" && (
          <div className="stack">
            {!activeRun ? (
              <div className="card">
                <div className="empty-state">
                  <div className="empty-icon">
                    <TabIcon tab="plan" />
                  </div>
                  <h3>No run selected</h3>
                  <p>Create a new run or choose one from Recent Runs to inspect its execution pipeline.</p>
                  <button className="btn btn-primary" onClick={() => setTab("runs")}>
                    Go to Runs
                  </button>
                </div>
              </div>
            ) : (
              <>
                <section className="card">
                  <div className="card-header">
                    <div>
                      <div className="row-actions">
                        <h2 className="card-title mono">{activeRun.id}</h2>
                        <span className={statusBadgeClass(activeRun.status)}>
                          {formatLabel(activeRun.status)}
                        </span>
                        <span className={`badge ${activeRun.dry_run ? "badge-warning" : "badge-primary"}`}>
                          {activeRun.dry_run ? "DRY RUN" : "LIVE MODE"}
                        </span>
                      </div>
                      <p className="card-subtitle">
                        {activeRun.step_count} planned steps · {activeRun.tokens_used} tokens used
                      </p>
                    </div>
                    <div className="row-actions">
                      <button
                        className="btn btn-secondary btn-sm"
                        onClick={() => copyText(activeRun.id)}
                      >
                        Copy ID
                      </button>
                      <button
                        className="btn btn-secondary btn-sm"
                        onClick={() => setTab("trace")}
                      >
                        View Trace ({trace.length})
                      </button>
                      <button
                        className="btn btn-primary"
                        onClick={handleExecute}
                        disabled={
                          busy !== null ||
                          activeRun.status === "succeeded" ||
                          activeRun.status === "denied"
                        }
                      >
                        {busy === "execute" ? (
                          <>
                            <span className="spinner" /> Executing…
                          </>
                        ) : (
                          "Execute Eligible Steps"
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="card-body">
                    <div className="run-goal-banner">
                      <strong>Goal</strong>
                      {activeRun.goal}
                    </div>

                    {/* Approval Gate Security Banner */}
                    {pendingApproval && activeRun.status === "awaiting_approval" && (
                      <div className="approval-card" style={{ marginBottom: 20 }}>
                        <div className="approval-head">
                          <div className="approval-title-group">
                            <div className="approval-icon" aria-hidden="true">
                              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                                <path d="M12 9v4M12 17h.01" />
                                <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
                              </svg>
                            </div>
                            <div>
                              <h3 className="approval-title">
                                Human Approval Required — Step {pendingApproval.payload.step_index} ({pendingApproval.tool_or_provider})
                              </h3>
                              <p className="approval-desc">
                                This operation performs a durable write and is bound to the exact SHA-256 digest of its arguments.
                              </p>
                            </div>
                          </div>
                          <span className="badge badge-warning">SIDE EFFECT</span>
                        </div>

                        {pendingApproval.payload.args && (
                          <div className="kv-grid">
                            {Object.entries(pendingApproval.payload.args).map(([k, v]) => (
                              <div className="kv-box" key={k}>
                                <div className="kv-key">{formatLabel(k)}</div>
                                <div className="kv-val mono">{String(v)}</div>
                              </div>
                            ))}
                          </div>
                        )}

                        <div className="digest-box">
                          <span>SHA-256: {pendingApproval.payload.required_digest}</span>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => copyText(pendingApproval.payload.required_digest)}
                          >
                            Copy Digest
                          </button>
                        </div>

                        <div className="approval-actions">
                          <button
                            className="btn btn-success"
                            disabled={busy !== null}
                            onClick={() =>
                              handleApprove(
                                pendingApproval.payload.step_index,
                                pendingApproval.payload.required_digest
                              )
                            }
                          >
                            {busy === "approve" ? (
                              <>
                                <span className="spinner" /> Approving…
                              </>
                            ) : (
                              "Approve & Execute"
                            )}
                          </button>
                          <button
                            className="btn btn-danger"
                            disabled={busy !== null}
                            onClick={() =>
                              handleReject(
                                pendingApproval.payload.step_index,
                                pendingApproval.payload.required_digest
                              )
                            }
                          >
                            {busy === "reject" ? "Rejecting…" : "Reject & Deny Run"}
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Chained 3-Step Pipeline */}
                    <h3 className="card-title" style={{ marginBottom: 12 }}>
                      Execution Pipeline &amp; Data Flow
                    </h3>
                    <div className="pipeline">
                      {(activeRun.plan || []).map((step: any, i: number) => {
                        const exec = executionsByStep[step.step_index];
                        const bindings = Object.entries(step.input_bindings || {}) as [string, string][];
                        return (
                          <React.Fragment key={step.step_index}>
                            {i > 0 && (
                              <div className="pipeline-connector">
                                <span className="pipeline-line" />
                                <span>Data passed from upstream step</span>
                              </div>
                            )}
                            <div className={`step-card ${step.side_effect ? "side-effect" : "read-only"}`}>
                              <div className="step-header">
                                <div className="step-title-group">
                                  <span className="step-num">{step.step_index}</span>
                                  <span className="step-name">{step.tool_name}</span>
                                </div>
                                <div className="step-badges">
                                  <span className={`badge ${step.side_effect ? "badge-warning" : "badge-info"}`}>
                                    {step.side_effect ? "Side Effect" : "Read Only"}
                                  </span>
                                  {exec ? (
                                    <span className={statusBadgeClass(exec.status)}>
                                      {formatLabel(exec.status)}
                                    </span>
                                  ) : (
                                    <span className="badge badge-neutral">Pending</span>
                                  )}
                                </div>
                              </div>

                              {bindings.length > 0 && (
                                <div className="bindings-row">
                                  {bindings.map(([argName, ref]) => (
                                    <span key={argName} className="binding-chip">
                                      {argName} ← {ref}
                                    </span>
                                  ))}
                                </div>
                              )}

                              <div className="step-meta">
                                <span>Timeout: <strong>{step.timeout_sec}s</strong></span>
                                {exec && <span>Attempts: <strong>{exec.attempt_count}</strong></span>}
                                {exec && <span>Latency: <strong>{exec.duration_ms}ms</strong></span>}
                                <span className="mono" style={{ fontSize: 11 }}>
                                  key: {step.idempotency_key}
                                </span>
                              </div>

                              <details className="details-block">
                                <summary>Inspect step JSON (arguments &amp; output)</summary>
                                <pre className="code-block">
                                  {JSON.stringify(
                                    {
                                      arguments: step.arguments,
                                      input_bindings: step.input_bindings,
                                      result: exec?.result ?? null,
                                    },
                                    null,
                                    2
                                  )}
                                </pre>
                              </details>
                            </div>
                          </React.Fragment>
                        );
                      })}
                    </div>
                  </div>
                </section>

                {/* Dry-Run Diff Table */}
                {activeRun.diff?.length > 0 && (
                  <section className="card">
                    <div className="card-header">
                      <div>
                        <h3 className="card-title">Dry-Run Proposed Diff</h3>
                        <p className="card-subtitle">
                          Zero state mutations occurred — these writes would run after human approval
                        </p>
                      </div>
                      <span className="badge badge-warning">NO SIDE EFFECTS</span>
                    </div>
                    <div className="data-table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Step</th>
                            <th>Tool</th>
                            <th>Effect</th>
                            <th>Proposed Arguments</th>
                            <th>Action Digest</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeRun.diff.map((d: any) => (
                            <tr key={d.step_index}>
                              <td className="mono">{d.step_index}</td>
                              <td className="mono" style={{ fontWeight: 600 }}>{d.tool_name}</td>
                              <td><span className="badge badge-warning">{d.effect}</span></td>
                              <td>
                                <pre className="code-block" style={{ marginTop: 0, maxHeight: 160 }}>
                                  {JSON.stringify(d.proposed_args, null, 2)}
                                </pre>
                              </td>
                              <td className="mono" style={{ fontSize: 11, wordBreak: "break-all", maxWidth: 200 }}>
                                {d.action_digest}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}
              </>
            )}
          </div>
        )}

        {/* ===================== TAB 3: TRACE ===================== */}
        {tab === "trace" && (
          <section className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">Structured Audit Trace ({filteredTrace.length} events)</h2>
                <p className="card-subtitle">
                  {activeRun
                    ? `Run ${activeRun.id} — chronological log of plans, limits, approvals, retries & calls`
                    : "Select or create a run to inspect its structured trace"}
                </p>
              </div>
              <div className="filter-bar">
                <div className="presets-list">
                  {(
                    [
                      { id: "all", label: "All" },
                      { id: "tools", label: "Tool Calls" },
                      { id: "approvals", label: "Approvals & Dry-Run" },
                      { id: "limits", label: "Limits" },
                      { id: "errors", label: "Retries & Errors" },
                    ] as { id: TraceFilter; label: string }[]
                  ).map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      className={`chip-btn ${traceFilter === f.id ? "active" : ""}`}
                      onClick={() => setTraceFilter(f.id)}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setShowRawTrace((v) => !v)}
                >
                  {showRawTrace ? "Timeline View" : "Raw JSON"}
                </button>
              </div>
            </div>

            <div className="card-body">
              {trace.length === 0 ? (
                <div className="empty-state">
                  <div className="empty-icon">
                    <TabIcon tab="trace" />
                  </div>
                  <h3>No trace events yet</h3>
                  <p>Launch a workflow or choose an existing run to inspect its event timeline.</p>
                  <button className="btn btn-primary" onClick={() => setTab("runs")}>
                    Go to Runs
                  </button>
                </div>
              ) : showRawTrace ? (
                <pre className="code-block" style={{ maxHeight: 560, marginTop: 0 }}>
                  {JSON.stringify(filteredTrace, null, 2)}
                </pre>
              ) : (
                <div className="timeline">
                  {filteredTrace.map((ev) => (
                    <div key={ev.sequence} className="timeline-item">
                      <div className={`timeline-node ${eventTone(ev.event_type, ev.status)}`}>
                        #{ev.sequence}
                      </div>
                      <div className="timeline-content">
                        <div className="timeline-top">
                          <div className="timeline-left">
                            <strong className="mono" style={{ fontSize: 12.5 }}>{ev.event_type}</strong>
                            <span className="badge badge-neutral mono">{ev.tool_or_provider}</span>
                            <span className={statusBadgeClass(ev.status)}>{formatLabel(ev.status)}</span>
                          </div>
                          <div className="timeline-right">
                            <span>Attempt {ev.attempt}</span>
                            {ev.duration_ms > 0 && <span className="mono">{ev.duration_ms}ms</span>}
                            <span>{new Date(ev.created_at).toLocaleTimeString()}</span>
                          </div>
                        </div>
                        <details className="details-block">
                          <summary>Payload details</summary>
                          <pre className="code-block">{JSON.stringify(ev.payload, null, 2)}</pre>
                        </details>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        )}

        {/* ===================== TAB 4: TOOLS ===================== */}
        {tab === "tools" && (
          <div className="tools-grid">
            {tools.map((tool) => (
              <section key={tool.name} className="card tool-card">
                <div className="card-header">
                  <div>
                    <div className="row-actions">
                      <h2 className="tool-name">{tool.name}</h2>
                      <span className="badge badge-neutral mono">v{tool.version}</span>
                    </div>
                    <p className="card-subtitle" style={{ marginTop: 4 }}>{tool.description}</p>
                  </div>
                </div>
                <div className="card-body">
                  <div className="row-actions">
                    <span className={`badge ${tool.side_effect ? "badge-warning" : "badge-info"}`}>
                      {tool.side_effect ? "Side Effect · Approval Gate" : "Read Only · Safe"}
                    </span>
                    <span className={`badge ${tool.idempotency_required ? "badge-primary" : "badge-neutral"}`}>
                      {tool.idempotency_required ? "Idempotency Required" : "Stateless Read"}
                    </span>
                  </div>

                  <div className="tool-specs">
                    <div className="spec-box">
                      <div className="spec-label">Timeout</div>
                      <div className="spec-value">{tool.timeout_sec}s</div>
                    </div>
                    <div className="spec-box">
                      <div className="spec-label">Burst Cap</div>
                      <div className="spec-value">{tool.rate_limit.capacity} calls</div>
                    </div>
                    <div className="spec-box">
                      <div className="spec-label">Refill Rate</div>
                      <div className="spec-value">{tool.rate_limit.refill_rate_per_sec}/s</div>
                    </div>
                  </div>

                  <details className="details-block">
                    <summary>Input JSON Schema</summary>
                    <pre className="code-block">{JSON.stringify(tool.input_schema, null, 2)}</pre>
                  </details>

                  <details className="details-block">
                    <summary>Output JSON Schema</summary>
                    <pre className="code-block">{JSON.stringify(tool.output_schema, null, 2)}</pre>
                  </details>
                </div>
              </section>
            ))}
          </div>
        )}

        {/* ===================== TAB 5: METRICS ===================== */}
        {tab === "metrics" && (
          <div className="stack">
            <section className="card">
              <div className="card-header">
                <div>
                  <h2 className="card-title">Live Token-Bucket Rate Limiters</h2>
                  <p className="card-subtitle">
                    Per-tool thread-safe buckets replenish continuously and return HTTP 429 + Retry-After when empty
                  </p>
                </div>
                <button className="btn btn-secondary btn-sm" onClick={refreshMeta}>
                  Refresh Buckets
                </button>
              </div>
              <div className="card-body">
                {bucketEntries.length === 0 ? (
                  <div className="empty-state">
                    <div className="empty-icon">
                      <TabIcon tab="metrics" />
                    </div>
                    <h3>No active buckets yet</h3>
                    <p>Run a workflow to initialize per-tool token buckets and view live capacity gauges.</p>
                  </div>
                ) : (
                  <div className="buckets-grid">
                    {bucketEntries.map(([name, state]) => {
                      const pct = Math.max(0, Math.min(100, (state.tokens / state.capacity) * 100));
                      const tone = pct <= 25 ? "low" : pct <= 60 ? "mid" : "";
                      return (
                        <div key={name} className="bucket-card">
                          <div className="bucket-header">
                            <span className="mono" style={{ fontWeight: 700, fontSize: 13 }}>{name}</span>
                            <span className={`badge ${pct <= 25 ? "badge-danger" : "badge-success"}`}>
                              {state.tokens} / {state.capacity}
                            </span>
                          </div>
                          <div className="bucket-track">
                            <div className={`bucket-fill ${tone}`} style={{ width: `${pct}%` }} />
                          </div>
                          <div className="bucket-foot">
                            <span>Available: <strong>{Math.round(pct)}%</strong></span>
                            <span>Refill: <strong>{state.refill_rate_per_sec}/sec</strong></span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </section>

            <section className="card">
              <div className="card-header">
                <div>
                  <h3 className="card-title">Raw Telemetry Snapshot</h3>
                  <p className="card-subtitle">JSON output from <code className="mono">GET /api/v1/metrics</code></p>
                </div>
              </div>
              <div className="card-body">
                <pre className="code-block" style={{ marginTop: 0 }}>
                  {JSON.stringify(metrics, null, 2)}
                </pre>
              </div>
            </section>
          </div>
        )}
      </main>

      <footer className="footer">
        <span>Topic 11 — Advanced Function Calling Runtime</span>
        <span className="mono">FastAPI · SQLAlchemy · React · Vite · TypeScript</span>
      </footer>
    </div>
  );
}
