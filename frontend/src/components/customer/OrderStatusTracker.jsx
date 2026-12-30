import StatusBadge from "../common/StatusBadge";

const STEPS = ["PENDING", "ACCEPTED", "PREPARING", "READY", "SERVED"];

export default function OrderStatusTracker({ status, rejectionReason = "" }) {
  if (status === "CANCELLED") {
    return (
      <div className="flex items-center gap-2">
        <StatusBadge value="CANCELLED" />
        <span className="text-xs text-red-600">This order was cancelled.</span>
      </div>
    );
  }

  if (status === "REJECTED") {
    return (
      <div className="space-y-1.5 rounded-xl border border-rose-200 bg-rose-50 p-3">
        <div className="flex items-center gap-2">
          <StatusBadge value="REJECTED" />
          <span className="text-xs font-semibold text-rose-800">
            Rejected by Kitchen
          </span>
        </div>
        {rejectionReason && (
          <p className="text-xs text-rose-700">Reason: {rejectionReason}</p>
        )}
      </div>
    );
  }

  const currentIdx = STEPS.indexOf(status);

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <StatusBadge value={status} />
        <span className="text-xs text-slate-500">
          {status === "PENDING"
            ? "Waiting for kitchen acceptance (you can edit or cancel)"
            : status === "SERVED"
            ? "Served — Enjoy your meal!"
            : "Order locked by kitchen"}
        </span>
      </div>

      <div className="grid grid-cols-5 gap-1">
        {STEPS.map((step, idx) => {
          const active = idx <= currentIdx;
          return (
            <div key={step} className="space-y-1">
              <div
                className={`h-1.5 rounded-full ${
                  active ? "bg-brand-600" : "bg-slate-200"
                }`}
              />
              <p
                className={`text-center text-[10px] font-semibold ${
                  active ? "text-brand-700" : "text-slate-400"
                }`}
              >
                {step}
              </p>
            </div>
          );
        })}
      </div>
    </div>
  );
}
