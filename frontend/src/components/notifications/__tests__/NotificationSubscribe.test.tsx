import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NotificationSubscribe } from "../NotificationSubscribe";

vi.mock("../../../utils/pushNotifications", () => ({
  createBrowserPushSubscription: vi.fn().mockResolvedValue({
    toJSON: () => ({
      endpoint: "https://push.example/sub/1",
      keys: { p256dh: "key-p256dh", auth: "key-auth" },
    }),
  }),
}));

describe("NotificationSubscribe", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
  });

  it("loads public locations and subscribes browser to alerts", async () => {
    const user = userEvent.setup();
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/notifications/locations")) {
        return new Response(
          JSON.stringify([
            {
              location_id: "JK-KAT-01",
              name: "Katra — Trikuta Foothills",
              admin_unit: "Reasi District, J&K",
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/notifications/push/public-key")) {
        return new Response(JSON.stringify({ public_key: "pub-vapid-key" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/notifications/push/subscribe")) {
        return new Response(
          JSON.stringify({
            subscription_id: "sub-1",
            channel: "browser",
            location_id: "JK-KAT-01",
            hazard_types: ["flood", "avalanche"],
            is_active: true,
            created_at: "2026-11-29T10:00:00Z",
          }),
          { status: 201, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/notifications/sms/subscribe")) {
        return new Response(
          JSON.stringify({
            subscription_id: "sub-sms-1",
            channel: "sms",
            location_id: "JK-KAT-01",
            hazard_types: ["flood", "avalanche"],
            is_active: false,
            phone_verified: false,
            created_at: "2026-11-29T10:00:00Z",
          }),
          { status: 201, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/notifications/sms/send-otp")) {
        return new Response(
          JSON.stringify({
            subscription_id: "sub-sms-1",
            expires_in_seconds: 300,
            cooldown_seconds: 60,
            message: "Verification code sent via SMS.",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/notifications/sms/verify-otp")) {
        return new Response(
          JSON.stringify({
            subscription_id: "sub-sms-1",
            channel: "sms",
            location_id: "JK-KAT-01",
            hazard_types: ["flood", "avalanche"],
            is_active: true,
            phone_verified: true,
            created_at: "2026-11-29T10:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response("{}", { status: 404 });
    });

    render(<NotificationSubscribe />);

    const select = await screen.findByLabelText(/select your location/i);
    await screen.findAllByRole("option", { name: /Katra — Trikuta Foothills/i });
    await user.selectOptions(select, "JK-KAT-01");

    await user.click(screen.getByRole("button", { name: /enable disaster alerts/i }));
    expect(
      await screen.findByText(/successfully subscribed to disaster alerts/i)
    ).toBeInTheDocument();
  });

  it("subscribes to SMS alerts and verifies 6-digit OTP", async () => {
    const user = userEvent.setup();
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/notifications/locations")) {
        return new Response(
          JSON.stringify([
            {
              location_id: "JK-KAT-01",
              name: "Katra — Trikuta Foothills",
              admin_unit: "Reasi District, J&K",
            },
          ]),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/notifications/sms/subscribe")) {
        return new Response(
          JSON.stringify({
            subscription_id: "sub-sms-1",
            channel: "sms",
            location_id: "JK-KAT-01",
            hazard_types: ["flood", "avalanche"],
            is_active: false,
            phone_verified: false,
            created_at: "2026-11-29T10:00:00Z",
          }),
          { status: 201, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/notifications/sms/send-otp")) {
        return new Response(
          JSON.stringify({
            subscription_id: "sub-sms-1",
            expires_in_seconds: 300,
            cooldown_seconds: 60,
            message: "Verification code sent via SMS.",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (url.endsWith("/notifications/sms/verify-otp")) {
        return new Response(
          JSON.stringify({
            subscription_id: "sub-sms-1",
            channel: "sms",
            location_id: "JK-KAT-01",
            hazard_types: ["flood", "avalanche"],
            is_active: true,
            phone_verified: true,
            created_at: "2026-11-29T10:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response("{}", { status: 404 });
    });

    render(<NotificationSubscribe />);

    const smsSelect = await screen.findByLabelText(/sms location/i);
    await screen.findAllByRole("option", { name: /Katra — Trikuta Foothills/i });
    await user.selectOptions(smsSelect, "JK-KAT-01");
    await user.type(screen.getByLabelText(/mobile number/i), "+919876543210");
    await user.click(screen.getByLabelText(/consent to receive emergency sms/i));
    await user.click(screen.getByRole("button", { name: /send otp/i }));

    const otpInput = await screen.findByLabelText(/enter 6-digit otp/i);
    await user.type(otpInput, "123456");
    await user.click(screen.getByRole("button", { name: /verify otp/i }));

    expect(
      await screen.findByText(/phone number verified\. sms disaster alerts are now active/i)
    ).toBeInTheDocument();
  });
});
