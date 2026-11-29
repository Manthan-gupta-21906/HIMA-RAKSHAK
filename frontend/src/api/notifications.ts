import { apiClient } from "./client";

export interface VapidPublicKeyResponse {
  public_key: string;
}

export interface BrowserPushSubscriptionData {
  endpoint: string;
  p256dh: string;
  auth: string;
}

export interface BrowserNotificationRequest {
  location_id: string;
  hazard_types: ("flood" | "avalanche")[];
  consent_given: true;
  push_subscription: BrowserPushSubscriptionData;
}

export interface SMSNotificationRequest {
  location_id: string;
  hazard_types: ("flood" | "avalanche")[];
  phone_number: string;
  consent_given: true;
}

export interface NotificationSubscriptionResponse {
  subscription_id: string;
  channel: "browser" | "sms";
  location_id: string;
  hazard_types: ("flood" | "avalanche")[];
  is_active: boolean;
  phone_verified?: boolean;
  created_at: string;
}

export interface SendOTPResponse {
  subscription_id: string;
  expires_in_seconds: number;
  cooldown_seconds: number;
  message: string;
}

export interface PublicNotificationStatus {
  active_browser_subscriptions: number;
  active_sms_subscriptions: number;
  total_sent: number;
  total_failed: number;
  total_pending: number;
  total_expired: number;
}

export interface NotificationStatistics {
  active_subscriptions: number;
  browser_subscriptions: number;
  sms_subscriptions: number;
  total_deliveries: number;
  sent_count: number;
  failed_count: number;
  pending_count: number;
  expired_count: number;
}

export interface NotificationDeliveryRecord {
  delivery_id: string;
  subscription_id: string;
  alert_id: string;
  channel: "browser" | "sms";
  event_key: string;
  status: "pending" | "sent" | "failed" | "expired";
  attempt_count: number;
  error_message: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface NotificationDeliveryListResponse {
  total: number;
  items: NotificationDeliveryRecord[];
}

export async function fetchVapidPublicKey(): Promise<string> {
  const response = await apiClient<VapidPublicKeyResponse>(
    "/notifications/push/public-key"
  );
  return response.public_key;
}

export async function subscribeBrowserNotifications(
  payload: BrowserNotificationRequest
): Promise<NotificationSubscriptionResponse> {
  return apiClient<NotificationSubscriptionResponse>(
    "/notifications/push/subscribe",
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export async function registerBrowserForAlerts(
  locationId: string,
  hazardTypes: ("flood" | "avalanche")[],
  subscription: PushSubscription
): Promise<NotificationSubscriptionResponse> {
  const subscriptionJson = subscription.toJSON();

  if (
    !subscriptionJson.endpoint ||
    !subscriptionJson.keys?.p256dh ||
    !subscriptionJson.keys?.auth
  ) {
    throw new Error("Browser subscription information is incomplete.");
  }

  return subscribeBrowserNotifications({
    location_id: locationId,
    hazard_types: hazardTypes,
    consent_given: true,
    push_subscription: {
      endpoint: subscriptionJson.endpoint,
      p256dh: subscriptionJson.keys.p256dh,
      auth: subscriptionJson.keys.auth,
    },
  });
}

export async function subscribeSmsNotifications(
  payload: SMSNotificationRequest
): Promise<NotificationSubscriptionResponse> {
  return apiClient<NotificationSubscriptionResponse>(
    "/notifications/sms/subscribe",
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export async function sendSmsOtp(subscriptionId: string): Promise<SendOTPResponse> {
  return apiClient<SendOTPResponse>("/notifications/sms/send-otp", {
    method: "POST",
    body: JSON.stringify({ subscription_id: subscriptionId }),
  });
}

export async function verifySmsOtp(
  subscriptionId: string,
  otpCode: string
): Promise<NotificationSubscriptionResponse> {
  return apiClient<NotificationSubscriptionResponse>("/notifications/sms/verify-otp", {
    method: "POST",
    body: JSON.stringify({ subscription_id: subscriptionId, otp_code: otpCode }),
  });
}

export async function unsubscribeNotification(
  subscriptionId: string
): Promise<NotificationSubscriptionResponse> {
  return apiClient<NotificationSubscriptionResponse>(
    `/notifications/${encodeURIComponent(subscriptionId)}`,
    { method: "DELETE" }
  );
}

export async function fetchPublicNotificationStatus(): Promise<PublicNotificationStatus> {
  return apiClient<PublicNotificationStatus>("/notifications/public-status");
}

export async function fetchNotificationStatistics(): Promise<NotificationStatistics> {
  return apiClient<NotificationStatistics>("/notifications/statistics");
}

export async function fetchNotificationDeliveries(): Promise<NotificationDeliveryListResponse> {
  return apiClient<NotificationDeliveryListResponse>("/notifications/deliveries");
}
