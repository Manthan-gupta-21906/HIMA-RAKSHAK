import { apiClient } from "./client";

export type AlertStatus = "active" | "acknowledged" | "in_progress" | "resolved";

export interface AlertActionRecord {
  alert_id: string;
  location_id: string;
  hazard_type: "flood" | "avalanche";
  risk_id?: string | null;
  priority_level: string;
  priority_score: number;
  title: string;
  recommendation: string;
  explanation: string[];
  status: AlertStatus;
  safe_verification_count?: number;
  acknowledged_by?: string | null;
  acknowledged_at?: string | null;
  action_note?: string | null;
  action_updated_at?: string | null;
  is_official_warning: boolean;
  created_at: string;
}

export interface AlertListResponse {
  total: number;
  items: AlertActionRecord[];
}

export interface AlertHistoryEntry {
  history_id: string;
  alert_id: string;
  previous_status: AlertStatus | null;
  new_status: AlertStatus;
  changed_by?: string;
  action_note: string | null;
  changed_at: string;
}

export interface AlertHistoryResponse {
  alert_id: string;
  total: number;
  items: AlertHistoryEntry[];
}

export async function fetchAlerts(locationId?: string): Promise<AlertListResponse> {
  const query = locationId ? `?location_id=${encodeURIComponent(locationId)}` : "";
  return apiClient<AlertListResponse>(`/alerts${query}`);
}

export async function fetchAlertHistory(
  alertId: string,
  includeAudit = false
): Promise<AlertHistoryResponse> {
  const suffix = includeAudit ? "/history/audit" : "/history";
  return apiClient<AlertHistoryResponse>(`/alerts/${encodeURIComponent(alertId)}${suffix}`);
}

export async function acknowledgeAlert(
  alertId: string,
  note?: string
): Promise<AlertActionRecord> {
  return apiClient<AlertActionRecord>(`/alerts/${encodeURIComponent(alertId)}/acknowledge`, {
    method: "POST",
    body: JSON.stringify(note ? { note } : {}),
  });
}

export async function updateAlertAction(
  alertId: string,
  status: AlertStatus,
  actionNote?: string
): Promise<AlertActionRecord> {
  return apiClient<AlertActionRecord>(`/alerts/${encodeURIComponent(alertId)}/action`, {
    method: "PATCH",
    body: JSON.stringify({
      status,
      action_note: actionNote || undefined,
    }),
  });
}
