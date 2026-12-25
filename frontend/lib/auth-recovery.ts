const OTP_COOLDOWN_KEY = "event-partner:otp-cooldown";
const OTP_COOLDOWN_SECONDS = 60;

export function getOtpCooldownSeconds() {
  if (typeof window === "undefined") return 0;
  const end = Number(window.sessionStorage.getItem(OTP_COOLDOWN_KEY) ?? 0);
  return Math.max(0, Math.ceil((end - Date.now()) / 1000));
}

export function startOtpCooldown(seconds = OTP_COOLDOWN_SECONDS) {
  if (typeof window === "undefined") return;
  window.sessionStorage.setItem(OTP_COOLDOWN_KEY, String(Date.now() + seconds * 1000));
}

export function clearOtpCooldown() {
  if (typeof window === "undefined") return;
  window.sessionStorage.removeItem(OTP_COOLDOWN_KEY);
}

export function isRateLimitError(error: { status?: number } | null) {
  return error?.status === 429;
}
