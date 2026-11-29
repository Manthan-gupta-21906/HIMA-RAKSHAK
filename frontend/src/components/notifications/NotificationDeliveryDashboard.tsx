import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  fetchNotificationDeliveries,
  fetchNotificationStatistics,
  fetchPublicNotificationStatus,
  type NotificationDeliveryRecord,
  type NotificationStatistics,
  type PublicNotificationStatus,
} from "../../api/notifications";
import { useOptionalAuth } from "../../context/AuthContext";
import { Badge, type BadgeTone } from "../ui/Badge";

const DELIVERY_TONE: Record<NotificationDeliveryRecord["status"], BadgeTone> = {
  sent: "clear",
  pending: "warning",
  failed: "emergency",
  expired: "neutral",
};

/** Displays public aggregate notification status and operator-only delivery history. */
export function NotificationDeliveryDashboard() {
  const { user } = useOptionalAuth();
  const isOperator = user?.role === "admin" || user?.role === "district_operator";

  const [publicStatus, setPublicStatus] = useState<PublicNotificationStatus | null>(null);
  const [stats, setStats] = useState<NotificationStatistics | null>(null);
  const [deliveries, setDeliveries] = useState<NotificationDeliveryRecord[]>([]);

  useEffect(() => {
    let mounted = true;
    fetchPublicNotificationStatus()
      .then((res) => {
        if (mounted) setPublicStatus(res);
      })
      .catch(() => {});

    if (isOperator) {
      Promise.allSettled([fetchNotificationStatistics(), fetchNotificationDeliveries()]).then(
        ([statsRes, delivRes]) => {
          if (!mounted) return;
          if (statsRes.status === "fulfilled") setStats(statsRes.value);
          if (delivRes.status === "fulfilled") setDeliveries(delivRes.value.items);
        }
      );
    }

    return () => {
      mounted = false;
    };
  }, [isOperator]);

  if (!publicStatus && !stats && deliveries.length === 0) {
    return null;
  }

  return (
    <section
      aria-label="Notification Delivery Status"
      className="bg-surface-card border border-border-hairline rounded-xl p-5 flex flex-col gap-4 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-border-hairline">
        <div>
          <span className="text-[10px] font-bold uppercase tracking-[0.08em] text-text-muted">
            Public &amp; Operator Notification Telemetry
          </span>
          <h2 className="text-base font-bold text-text-primary tracking-tight">
            Notification Delivery Overview
          </h2>
        </div>
        <Link
          to="/notifications"
          className="px-3.5 py-1.5 rounded-full bg-surface-container hover:bg-surface-container-high text-xs font-semibold text-text-primary transition-colors"
        >
          Manage Subscriptions
        </Link>
      </div>

      {publicStatus ? (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 rounded-lg bg-surface-container-low border border-border-hairline">
            <span className="text-[10px] font-bold uppercase text-text-muted">Browser Active</span>
            <p className="text-lg font-bold text-text-primary">
              {publicStatus.active_browser_subscriptions}
            </p>
          </div>
          <div className="p-3 rounded-lg bg-surface-container-low border border-border-hairline">
            <span className="text-[10px] font-bold uppercase text-text-muted">SMS Verified</span>
            <p className="text-lg font-bold text-text-primary">
              {publicStatus.active_sms_subscriptions}
            </p>
          </div>
          <div className="p-3 rounded-lg bg-surface-container-low border border-border-hairline">
            <span className="text-[10px] font-bold uppercase text-text-muted">Sent</span>
            <p className="text-lg font-bold text-alert-green">{publicStatus.total_sent}</p>
          </div>
          <div className="p-3 rounded-lg bg-surface-container-low border border-border-hairline">
            <span className="text-[10px] font-bold uppercase text-text-muted">
              Failed / Expired
            </span>
            <p className="text-lg font-bold text-emergency-red">
              {publicStatus.total_failed + publicStatus.total_expired}
            </p>
          </div>
        </div>
      ) : null}

      {isOperator && deliveries.length > 0 ? (
        <div className="flex flex-col gap-2 pt-2 border-t border-border-hairline">
          <h3 className="text-xs font-bold uppercase tracking-wider text-text-muted">
            Recent Operator Delivery Log ({stats?.total_deliveries ?? deliveries.length})
          </h3>
          <div className="flex flex-col gap-1.5">
            {deliveries.slice(0, 8).map((d) => (
              <div
                key={d.delivery_id}
                className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg bg-surface-container-low border border-border-hairline text-xs"
              >
                <div className="flex items-center gap-2">
                  <Badge tone={DELIVERY_TONE[d.status]}>{d.status}</Badge>
                  <span className="font-semibold uppercase text-text-primary">{d.channel}</span>
                  <span className="font-mono text-[11px] text-text-muted">{d.alert_id}</span>
                </div>
                <div className="text-[11px] text-text-muted">
                  Attempts: {d.attempt_count}
                  {d.error_message ? ` • ${d.error_message}` : ""}
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </section>
  );
}
