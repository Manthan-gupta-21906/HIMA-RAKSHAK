import { useEffect, useState } from "react";
import {
  acknowledgeAlert,
  fetchAlertHistory,
  fetchAlerts,
  updateAlertAction,
  type AlertActionRecord,
  type AlertHistoryEntry,
  type AlertStatus,
} from "../../api/alerts";
import { useOptionalAuth } from "../../context/AuthContext";
import { Badge, type BadgeTone } from "../ui/Badge";
import { Button } from "../ui/Button";

const STATUS_LABEL: Record<AlertStatus, string> = {
  active: "ACTIVE",
  acknowledged: "ACKNOWLEDGED",
  in_progress: "IN PROGRESS",
  resolved: "RESOLVED",
};

const STATUS_TONE: Record<AlertStatus, BadgeTone> = {
  active: "emergency",
  acknowledged: "warning",
  in_progress: "dgre",
  resolved: "clear",
};

const PRIORITY_TONE: Record<string, BadgeTone> = {
  CRITICAL: "emergency",
  HIGH: "warning",
  MEDIUM: "neutral",
};

/** Operational alert management panel with role-aware lifecycle actions and history. */
export function AlertManagementPanel() {
  const { user } = useOptionalAuth();
  const isOperator = user?.role === "admin" || user?.role === "district_operator";

  const [alerts, setAlerts] = useState<AlertActionRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [history, setHistory] = useState<AlertHistoryEntry[]>([]);
  const [noteInput, setNoteInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    fetchAlerts()
      .then((res) => {
        if (!mounted) return;
        setAlerts(res.items);
        if (res.items.length > 0) {
          setSelectedId((prev) => prev ?? res.items[0].alert_id);
        }
      })
      .catch(() => {
        // Offline or mock test environment: keep empty list without disrupting overview.
      });
    return () => {
      mounted = false;
    };
  }, []);

  const activeAlert = alerts.find((a) => a.alert_id === selectedId) ?? alerts[0] ?? null;

  useEffect(() => {
    if (!activeAlert) {
      setHistory([]);
      return;
    }
    let mounted = true;
    fetchAlertHistory(activeAlert.alert_id, isOperator)
      .then((res) => {
        if (mounted) setHistory(res.items);
      })
      .catch(() => {
        if (mounted) setHistory([]);
      });
    return () => {
      mounted = false;
    };
  }, [activeAlert?.alert_id, activeAlert?.status, isOperator]);

  if (alerts.length === 0) {
    return null;
  }

  const refreshSelected = async (updated: AlertActionRecord) => {
    setAlerts((prev) => prev.map((a) => (a.alert_id === updated.alert_id ? updated : a)));
    setNoteInput("");
    try {
      const hist = await fetchAlertHistory(updated.alert_id, isOperator);
      setHistory(hist.items);
    } catch {
      // ignore history refresh failure
    }
  };

  const handleAcknowledge = async () => {
    if (!activeAlert) return;
    setBusy(true);
    setActionError(null);
    try {
      const updated = await acknowledgeAlert(activeAlert.alert_id, noteInput.trim() || undefined);
      await refreshSelected(updated);
    } catch (err) {
      setActionError((err as Error).message || "Failed to acknowledge alert.");
    } finally {
      setBusy(false);
    }
  };

  const handleStatusChange = async (nextStatus: AlertStatus) => {
    if (!activeAlert) return;
    setBusy(true);
    setActionError(null);
    try {
      const updated = await updateAlertAction(
        activeAlert.alert_id,
        nextStatus,
        noteInput.trim() || undefined
      );
      await refreshSelected(updated);
    } catch (err) {
      setActionError((err as Error).message || "Failed to update alert status.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      aria-label="Alert Management"
      className="bg-surface-card border border-border-hairline rounded-xl p-5 flex flex-col gap-4 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-border-hairline">
        <div>
          <span className="text-[10px] font-bold uppercase tracking-[0.08em] text-text-muted">
            Operational Response Lifecycle
          </span>
          <h2 className="text-base font-bold text-text-primary tracking-tight">
            Alert Management
          </h2>
        </div>
        <Badge tone="neutral">{alerts.length} Active / Recent</Badge>
      </div>

      {alerts.length > 1 ? (
        <div className="flex flex-wrap gap-2">
          {alerts.map((a) => (
            <button
              key={a.alert_id}
              type="button"
              onClick={() => {
                setSelectedId(a.alert_id);
                setActionError(null);
              }}
              className={`px-3 py-1.5 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
                activeAlert?.alert_id === a.alert_id
                  ? "bg-primary-container text-on-primary border-primary-container"
                  : "bg-surface-container-low text-on-surface-variant border-border-hairline hover:bg-surface-container"
              }`}
            >
              {a.hazard_type.toUpperCase()} • {a.location_id} ({STATUS_LABEL[a.status]})
            </button>
          ))}
        </div>
      ) : null}

      {activeAlert ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          <div className="lg:col-span-7 flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Badge tone={PRIORITY_TONE[activeAlert.priority_level] ?? "neutral"}>
                  {activeAlert.priority_level}
                </Badge>
                <Badge tone={STATUS_TONE[activeAlert.status]}>
                  {STATUS_LABEL[activeAlert.status]}
                </Badge>
              </div>
              <span className="text-[11px] font-mono text-text-muted">
                Alert ID: {activeAlert.alert_id}
              </span>
            </div>

            <div>
              <h3 className="text-base font-bold text-text-primary">{activeAlert.title}</h3>
              <p className="text-[11px] text-text-muted mt-0.5">
                Generated: {new Date(activeAlert.created_at).toLocaleString()}
              </p>
              <p className="text-xs text-secondary mt-2">{activeAlert.recommendation}</p>
            </div>

            {actionError ? (
              <div
                role="alert"
                className="p-2.5 rounded-lg bg-danger-surface border border-danger-border text-danger-text text-xs font-medium"
              >
                {actionError}
              </div>
            ) : null}

            {isOperator ? (
              <div className="pt-3 border-t border-border-hairline flex flex-col gap-3">
                <div className="flex flex-col gap-1.5">
                  <label
                    htmlFor="alert-operator-notes"
                    className="text-xs font-semibold text-text-primary"
                  >
                    Operator notes
                  </label>
                  <textarea
                    id="alert-operator-notes"
                    rows={2}
                    value={noteInput}
                    onChange={(e) => setNoteInput(e.target.value)}
                    placeholder="Enter action details..."
                    className="w-full p-2.5 rounded-lg bg-surface-container-lowest border border-border-hairline text-xs text-text-primary focus:outline-none focus:border-primary-container"
                  />
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={busy || activeAlert.status !== "active"}
                    onClick={handleAcknowledge}
                  >
                    Acknowledge alert
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={busy || activeAlert.status !== "acknowledged"}
                    onClick={() => handleStatusChange("in_progress")}
                  >
                    Start response
                  </Button>
                  <Button
                    type="button"
                    disabled={busy || activeAlert.status !== "in_progress"}
                    onClick={() => handleStatusChange("resolved")}
                  >
                    Resolve alert
                  </Button>
                </div>
              </div>
            ) : null}
          </div>

          <div className="lg:col-span-5 bg-surface-container-low border border-border-hairline rounded-xl p-4 flex flex-col gap-2.5">
            <h4 className="text-xs font-bold uppercase tracking-wider text-text-muted">
              Lifecycle History
            </h4>
            {history.length === 0 ? (
              <p className="text-xs text-text-muted">No status transitions recorded yet.</p>
            ) : (
              <ol className="flex flex-col gap-2">
                {history.map((entry) => (
                  <li
                    key={entry.history_id}
                    className="text-xs border-l-2 border-border-hairline pl-3 py-0.5 flex flex-col gap-0.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-text-primary">
                        {entry.previous_status
                          ? `${STATUS_LABEL[entry.previous_status]} → ${STATUS_LABEL[entry.new_status]}`
                          : STATUS_LABEL[entry.new_status]}
                      </span>
                      <span className="text-[10px] text-text-muted">
                        {new Date(entry.changed_at).toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </span>
                    </div>
                    {entry.changed_by ? (
                      <span className="text-[11px] text-text-muted">By: {entry.changed_by}</span>
                    ) : null}
                    {entry.action_note ? (
                      <span className="text-[11px] text-secondary">{entry.action_note}</span>
                    ) : null}
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      ) : null}
    </section>
  );
}
