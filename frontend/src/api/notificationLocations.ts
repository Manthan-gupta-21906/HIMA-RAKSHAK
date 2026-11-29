import { apiClient } from "./client";

export interface NotificationLocation {
  location_id: string;
  name: string;
  admin_unit: string;
}

export async function fetchNotificationLocations(): Promise<
  NotificationLocation[]
> {
  return apiClient<NotificationLocation[]>("/notifications/locations");
}
