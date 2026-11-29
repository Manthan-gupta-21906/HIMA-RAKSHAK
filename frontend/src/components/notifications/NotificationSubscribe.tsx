import { useEffect, useState } from "react";

import {
  fetchVapidPublicKey,
  registerBrowserForAlerts,
  sendSmsOtp,
  subscribeSmsNotifications,
  unsubscribeNotification,
  verifySmsOtp,
} from "../../api/notifications";
import {
  fetchNotificationLocations,
  type NotificationLocation,
} from "../../api/notificationLocations";
import { createBrowserPushSubscription } from "../../utils/pushNotifications";

export function NotificationSubscribe() {
  const [locations, setLocations] = useState<NotificationLocation[]>([]);
  const [locationId, setLocationId] = useState("");
  const [flood, setFlood] = useState(true);
  const [avalanche, setAvalanche] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [browserSubId, setBrowserSubId] = useState<string | null>(null);

  // SMS subscription & OTP state
  const [smsLocationId, setSmsLocationId] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [smsFlood, setSmsFlood] = useState(true);
  const [smsAvalanche, setSmsAvalanche] = useState(true);
  const [smsConsent, setSmsConsent] = useState(false);
  const [smsSubId, setSmsSubId] = useState<string | null>(null);
  const [otpCode, setOtpCode] = useState("");
  const [smsLoading, setSmsLoading] = useState(false);
  const [smsError, setSmsError] = useState("");
  const [smsMessage, setSmsMessage] = useState("");
  const [smsVerified, setSmsVerified] = useState(false);

  // Unsubscribe state
  const [unsubId, setUnsubId] = useState("");
  const [unsubMsg, setUnsubMsg] = useState("");
  const [unsubError, setUnsubError] = useState("");

  useEffect(() => {
    fetchNotificationLocations()
      .then(setLocations)
      .catch((err: Error) => setError(err.message));
  }, []);

  async function handleSubscribe() {
    setError("");
    setMessage("");

    if (!locationId) {
      setError("Please select your location.");
      return;
    }

    const hazardTypes: ("flood" | "avalanche")[] = [];
    if (flood) hazardTypes.push("flood");
    if (avalanche) hazardTypes.push("avalanche");

    if (hazardTypes.length === 0) {
      setError("Select at least one disaster type.");
      return;
    }

    try {
      setLoading(true);
      const publicKey = await fetchVapidPublicKey();
      const subscription = await createBrowserPushSubscription(publicKey);
      const created = await registerBrowserForAlerts(locationId, hazardTypes, subscription);
      setBrowserSubId(created.subscription_id);
      setUnsubId(created.subscription_id);
      setMessage("You have successfully subscribed to disaster alerts.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Subscription failed.");
    } finally {
      setLoading(false);
    }
  }

  async function handleSendOtp() {
    setSmsError("");
    setSmsMessage("");

    if (!smsLocationId) {
      setSmsError("Please select your location for SMS alerts.");
      return;
    }
    if (!/^\+[1-9]\d{7,14}$/.test(phoneNumber.trim())) {
      setSmsError("Enter a valid mobile number in international format (e.g. +919876543210).");
      return;
    }
    const hazardTypes: ("flood" | "avalanche")[] = [];
    if (smsFlood) hazardTypes.push("flood");
    if (smsAvalanche) hazardTypes.push("avalanche");
    if (hazardTypes.length === 0) {
      setSmsError("Select at least one disaster type for SMS alerts.");
      return;
    }
    if (!smsConsent) {
      setSmsError("Please confirm SMS notification consent.");
      return;
    }

    try {
      setSmsLoading(true);
      const sub = await subscribeSmsNotifications({
        location_id: smsLocationId,
        hazard_types: hazardTypes,
        phone_number: phoneNumber.trim(),
        consent_given: true,
      });
      setSmsSubId(sub.subscription_id);
      setUnsubId(sub.subscription_id);
      await sendSmsOtp(sub.subscription_id);
      setSmsMessage("Verification OTP sent to your mobile number.");
    } catch (err) {
      setSmsError(err instanceof Error ? err.message : "Failed to send OTP.");
    } finally {
      setSmsLoading(false);
    }
  }

  async function handleVerifyOtp() {
    setSmsError("");
    setSmsMessage("");
    if (!smsSubId) {
      setSmsError("Request an OTP first.");
      return;
    }
    if (!/^\d{6}$/.test(otpCode.trim())) {
      setSmsError("Enter the 6-digit verification code.");
      return;
    }

    try {
      setSmsLoading(true);
      await verifySmsOtp(smsSubId, otpCode.trim());
      setSmsVerified(true);
      setSmsMessage("Phone number verified. SMS disaster alerts are now active.");
    } catch (err) {
      setSmsError(err instanceof Error ? err.message : "OTP verification failed.");
    } finally {
      setSmsLoading(false);
    }
  }

  async function handleUnsubscribe() {
    setUnsubMsg("");
    setUnsubError("");
    if (!unsubId.trim()) {
      setUnsubError("Enter a subscription ID to unsubscribe.");
      return;
    }
    try {
      await unsubscribeNotification(unsubId.trim());
      setUnsubMsg("Successfully unsubscribed from disaster alerts.");
    } catch (err) {
      setUnsubError(err instanceof Error ? err.message : "Unsubscribe failed.");
    }
  }

  return (
    <main className="max-w-3xl mx-auto my-8 px-4 flex flex-col gap-6">
      <div className="bg-surface-card border border-border-hairline rounded-xl p-6 flex flex-col gap-4 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-text-primary tracking-tight">
            HIMA-RAKSHAK Disaster Notifications
          </h1>
          <p className="text-xs sm:text-sm text-secondary mt-1">
            Receive flood and avalanche notifications for your selected location.
            No account registration is required.
          </p>
        </div>

        <div className="flex flex-col gap-1.5">
          <label
            htmlFor="notification-location"
            className="text-xs font-semibold text-text-primary"
          >
            Select your location
          </label>
          <select
            id="notification-location"
            value={locationId}
            onChange={(event) => setLocationId(event.target.value)}
            className="h-10 px-3 rounded-lg bg-surface-container-lowest border border-border-hairline text-xs font-medium text-text-primary"
          >
            <option value="">Choose location</option>
            {locations.map((location) => (
              <option key={location.location_id} value={location.location_id}>
                {location.name} - {location.admin_unit}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-2">
          <h3 className="text-xs font-semibold text-text-primary">
            Select disaster types
          </h3>
          <label className="inline-flex items-center gap-2 text-xs text-text-primary cursor-pointer">
            <input
              type="checkbox"
              checked={flood}
              onChange={(event) => setFlood(event.target.checked)}
            />
            Flood alerts
          </label>
          <label className="inline-flex items-center gap-2 text-xs text-text-primary cursor-pointer">
            <input
              type="checkbox"
              checked={avalanche}
              onChange={(event) => setAvalanche(event.target.checked)}
            />
            Avalanche alerts
          </label>
        </div>

        <p className="text-[11px] text-text-muted">
          By subscribing, you consent to receive browser notifications for the
          selected hazards and location. You can unsubscribe later.
        </p>

        <button
          type="button"
          onClick={handleSubscribe}
          disabled={loading || locations.length === 0}
          className="h-10 px-5 rounded-full bg-primary-container text-on-primary text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer self-start"
        >
          {loading ? "Subscribing..." : "Enable Disaster Alerts"}
        </button>

        {browserSubId ? (
          <p className="text-[11px] font-mono text-text-muted">
            Subscription ID: {browserSubId}
          </p>
        ) : null}
        {error && (
          <p role="alert" className="text-xs text-error font-medium">
            {error}
          </p>
        )}
        {message && (
          <p role="status" className="text-xs text-alert-green font-semibold">
            {message}
          </p>
        )}
      </div>

      <section
        aria-label="SMS Disaster Alerts"
        className="bg-surface-card border border-border-hairline rounded-xl p-6 flex flex-col gap-4 shadow-xs"
      >
        <div>
          <h2 className="text-lg font-bold text-text-primary tracking-tight">
            SMS Disaster Alerts (OTP Verified)
          </h2>
          <p className="text-xs text-secondary mt-0.5">
            Register a mobile number in international format (+91...) and verify with a 6-digit OTP.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="sms-location" className="text-xs font-semibold text-text-primary">
              SMS Location
            </label>
            <select
              id="sms-location"
              value={smsLocationId}
              onChange={(event) => setSmsLocationId(event.target.value)}
              className="h-10 px-3 rounded-lg bg-surface-container-lowest border border-border-hairline text-xs font-medium text-text-primary"
            >
              <option value="">Choose location</option>
              {locations.map((location) => (
                <option key={location.location_id} value={location.location_id}>
                  {location.name} - {location.admin_unit}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label htmlFor="sms-phone" className="text-xs font-semibold text-text-primary">
              Mobile Number
            </label>
            <input
              id="sms-phone"
              type="tel"
              value={phoneNumber}
              onChange={(event) => setPhoneNumber(event.target.value)}
              placeholder="+919876543210"
              className="h-10 px-3 rounded-lg bg-surface-container-lowest border border-border-hairline text-xs text-text-primary"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-4">
          <label className="inline-flex items-center gap-2 text-xs text-text-primary cursor-pointer">
            <input
              type="checkbox"
              checked={smsFlood}
              onChange={(event) => setSmsFlood(event.target.checked)}
            />
            SMS Flood alerts
          </label>
          <label className="inline-flex items-center gap-2 text-xs text-text-primary cursor-pointer">
            <input
              type="checkbox"
              checked={smsAvalanche}
              onChange={(event) => setSmsAvalanche(event.target.checked)}
            />
            SMS Avalanche alerts
          </label>
        </div>

        <label className="inline-flex items-center gap-2 text-xs text-text-primary cursor-pointer">
          <input
            type="checkbox"
            checked={smsConsent}
            onChange={(event) => setSmsConsent(event.target.checked)}
          />
          I consent to receive emergency SMS notifications for the selected location and hazards.
        </label>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={handleSendOtp}
            disabled={smsLoading || locations.length === 0}
            className="h-10 px-5 rounded-full bg-secondary-container text-primary-container text-xs font-semibold hover:bg-surface-container-high disabled:opacity-50 cursor-pointer"
          >
            {smsLoading ? "Sending..." : "Send OTP"}
          </button>
        </div>

        {smsSubId && !smsVerified ? (
          <div className="pt-3 border-t border-border-hairline flex flex-wrap items-end gap-3">
            <div className="flex flex-col gap-1.5">
              <label htmlFor="sms-otp" className="text-xs font-semibold text-text-primary">
                Enter 6-digit OTP
              </label>
              <input
                id="sms-otp"
                type="text"
                inputMode="numeric"
                maxLength={6}
                value={otpCode}
                onChange={(event) => setOtpCode(event.target.value)}
                placeholder="123456"
                className="h-10 w-40 px-3 rounded-lg bg-surface-container-lowest border border-border-hairline text-xs text-text-primary font-mono"
              />
            </div>
            <button
              type="button"
              onClick={handleVerifyOtp}
              disabled={smsLoading}
              className="h-10 px-5 rounded-full bg-primary-container text-on-primary text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer"
            >
              Verify OTP
            </button>
          </div>
        ) : null}

        {smsError && (
          <p role="alert" className="text-xs text-error font-medium">
            {smsError}
          </p>
        )}
        {smsMessage && (
          <p role="status" className="text-xs text-alert-green font-semibold">
            {smsMessage}
          </p>
        )}
      </section>

      <section
        aria-label="Manage Subscription"
        className="bg-surface-card border border-border-hairline rounded-xl p-6 flex flex-col gap-3 shadow-xs"
      >
        <h2 className="text-sm font-bold text-text-primary">Unsubscribe</h2>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            aria-label="Subscription ID"
            value={unsubId}
            onChange={(event) => setUnsubId(event.target.value)}
            placeholder="Paste subscription ID"
            className="h-9 flex-1 min-w-[200px] px-3 rounded-lg bg-surface-container-lowest border border-border-hairline text-xs font-mono text-text-primary"
          />
          <button
            type="button"
            onClick={handleUnsubscribe}
            className="h-9 px-4 rounded-full bg-surface-container hover:bg-surface-container-high text-xs font-semibold text-text-primary cursor-pointer"
          >
            Unsubscribe
          </button>
        </div>
        {unsubError && (
          <p role="alert" className="text-xs text-error font-medium">
            {unsubError}
          </p>
        )}
        {unsubMsg && (
          <p role="status" className="text-xs text-alert-green font-semibold">
            {unsubMsg}
          </p>
        )}
      </section>
    </main>
  );
}
