import { CheckCircle2, KeyRound, Phone, User, X } from "lucide-react";
import { useEffect, useState } from "react";
import { sendCustomerOtp, verifyCustomerOtp } from "../../api/loyaltyApi";

const INDIAN_MOBILE_REGEX = /^[6-9]\d{9}$/;

function extractErrorMessage(err) {
  const data = err?.response?.data;
  if (!data) return "Something went wrong. Please try again.";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  if (data.mobile_number) return [].concat(data.mobile_number)[0];
  if (data.otp) return [].concat(data.otp)[0];
  if (data.full_name) return [].concat(data.full_name)[0];
  return JSON.stringify(data);
}

export default function OtpVerificationModal({
  isOpen,
  qrToken,
  onClose,
  onVerified,
}) {
  const [step, setStep] = useState("PHONE"); // PHONE | VERIFY
  const [mobileInput, setMobileInput] = useState("");
  const [fullNameInput, setFullNameInput] = useState("");
  const [requiresName, setRequiresName] = useState(false);
  const [otpInput, setOtpInput] = useState("");
  const [maskedMobile, setMaskedMobile] = useState("");
  const [devOtp, setDevOtp] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (cooldown <= 0) return undefined;
    const timer = setTimeout(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearTimeout(timer);
  }, [cooldown]);

  useEffect(() => {
    if (!isOpen) return;
    setStep("PHONE");
    setOtpInput("");
    setDevOtp("");
    setError("");
    setRequiresName(false);
    setFullNameInput("");
  }, [isOpen, qrToken]);

  if (!isOpen) return null;

  const normalizedDigits = mobileInput.replace(/[\s\-()]+/g, "").replace(/^(?:\+91|91)/, "");

  const handleSendOtp = async (e) => {
    e?.preventDefault();
    if (!INDIAN_MOBILE_REGEX.test(normalizedDigits)) {
      setError("Enter a valid 10-digit Indian mobile number starting with 6-9.");
      return;
    }

    setLoading(true);
    setError("");
    try {
      const data = await sendCustomerOtp({
        mobile_number: normalizedDigits,
        qr_token: qrToken,
      });
      setMaskedMobile(data.masked_mobile || normalizedDigits);
      setDevOtp(data.dev_otp || "");
      setCooldown(data.resend_cooldown_seconds || 60);
      setStep("VERIFY");
    } catch (err) {
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e) => {
    e.preventDefault();
    if (!/^\d{6}$/.test(otpInput.trim())) {
      setError("Please enter the 6-digit OTP.");
      return;
    }
    if (requiresName && fullNameInput.trim().length < 2) {
      setError("Please enter your full name to complete first-time verification.");
      return;
    }

    setLoading(true);
    setError("");
    try {
      const data = await verifyCustomerOtp({
        mobile_number: normalizedDigits,
        otp: otpInput.trim(),
        full_name: fullNameInput.trim() || undefined,
        qr_token: qrToken,
      });
      onVerified(data);
    } catch (err) {
      const respData = err?.response?.data;
      if (respData?.requires_name) {
        setRequiresName(true);
      }
      setError(extractErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/60 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-2 border-b border-slate-100 pb-3">
          <div>
            <h3 className="text-base font-bold text-slate-900">
              Verify Your Mobile Number
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Quick OTP check so the kitchen knows who ordered at your table.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {error && (
          <div className="mt-4 rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-medium text-red-700">
            {error}
          </div>
        )}

        {step === "PHONE" ? (
          <form onSubmit={handleSendOtp} className="mt-4 space-y-4">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                10-Digit Indian Mobile Number *
              </label>
              <div className="flex items-center overflow-hidden rounded-xl border border-slate-300 focus-within:border-brand-500">
                <span className="border-r border-slate-200 bg-slate-50 px-3 py-2.5 text-sm font-semibold text-slate-600">
                  +91
                </span>
                <input
                  type="tel"
                  inputMode="numeric"
                  maxLength={10}
                  value={mobileInput}
                  onChange={(e) => setMobileInput(e.target.value.replace(/\D/g, ""))}
                  placeholder="9876543210"
                  required
                  className="w-full px-3 py-2.5 text-sm focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                Full Name <span className="font-normal text-slate-400">(Required for new diners)</span>
              </label>
              <div className="flex items-center gap-2 rounded-xl border border-slate-300 px-3 py-2 focus-within:border-brand-500">
                <User className="h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  maxLength={100}
                  value={fullNameInput}
                  onChange={(e) => setFullNameInput(e.target.value)}
                  placeholder="Enter your name (returning diners auto-load)"
                  className="w-full text-sm focus:outline-none"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 py-2.5 text-sm font-bold text-white hover:bg-brand-700 disabled:opacity-60"
            >
              <Phone className="h-4 w-4" />
              {loading ? "Sending OTP..." : "Send Verification OTP"}
            </button>
          </form>
        ) : (
          <form onSubmit={handleVerifyOtp} className="mt-4 space-y-4">
            <div className="rounded-xl bg-slate-50 p-3 text-xs text-slate-600">
              OTP sent to <strong className="text-slate-900">{maskedMobile}</strong>.
              <button
                type="button"
                onClick={() => {
                  setStep("PHONE");
                  setError("");
                  setOtpInput("");
                }}
                className="ml-2 font-semibold text-brand-600 hover:underline"
              >
                Change
              </button>
            </div>

            {devOtp && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-800">
                Development Mode OTP (ConsoleProvider):{" "}
                <strong className="font-mono text-sm tracking-widest">{devOtp}</strong>
              </div>
            )}

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700">
                6-Digit OTP *
              </label>
              <div className="flex items-center gap-2 rounded-xl border border-slate-300 px-3 py-2 focus-within:border-brand-500">
                <KeyRound className="h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  value={otpInput}
                  onChange={(e) => setOtpInput(e.target.value.replace(/\D/g, ""))}
                  placeholder="Enter 6-digit OTP"
                  required
                  className="w-full font-mono text-sm tracking-widest focus:outline-none"
                />
              </div>
            </div>

            {(requiresName || fullNameInput) && (
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700">
                  Full Name {requiresName ? "*" : "(Optional if returning diner)"}
                </label>
                <div className="flex items-center gap-2 rounded-xl border border-slate-300 px-3 py-2 focus-within:border-brand-500">
                  <User className="h-4 w-4 text-slate-400" />
                  <input
                    type="text"
                    maxLength={100}
                    value={fullNameInput}
                    onChange={(e) => setFullNameInput(e.target.value)}
                    placeholder="Enter your full name"
                    required={requiresName}
                    className="w-full text-sm focus:outline-none"
                  />
                </div>
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 py-2.5 text-sm font-bold text-white hover:bg-brand-700 disabled:opacity-60"
            >
              <CheckCircle2 className="h-4 w-4" />
              {loading ? "Verifying..." : "Verify & Continue"}
            </button>

            <div className="text-center">
              <button
                type="button"
                disabled={cooldown > 0 || loading}
                onClick={handleSendOtp}
                className="text-xs font-semibold text-brand-600 hover:underline disabled:text-slate-400 disabled:no-underline"
              >
                {cooldown > 0 ? `Resend OTP in ${cooldown}s` : "Resend OTP"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
