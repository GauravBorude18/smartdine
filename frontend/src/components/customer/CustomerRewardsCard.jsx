import { Award, ChevronDown, ChevronUp, Coins, History } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchCustomerRewards } from "../../api/loyaltyApi";
import { formatCurrency } from "../../utils/formatCurrency";

const TX_BADGE = {
  EARNED: "bg-emerald-100 text-emerald-800",
  REDEEMED: "bg-indigo-100 text-indigo-800",
  RELEASED: "bg-sky-100 text-sky-800",
  EXPIRED: "bg-rose-100 text-rose-800",
  ADJUSTED: "bg-amber-100 text-amber-800",
};

export default function CustomerRewardsCard({ qrToken, loyaltyCustomer, refreshKey = 0 }) {
  const [rewards, setRewards] = useState(loyaltyCustomer?.reward_summary || null);
  const [showHistory, setShowHistory] = useState(false);

  useEffect(() => {
    if (!loyaltyCustomer) {
      setRewards(null);
      return;
    }
    if (loyaltyCustomer.reward_summary && refreshKey === 0) {
      setRewards(loyaltyCustomer.reward_summary);
    }
    let cancelled = false;
    fetchCustomerRewards(qrToken)
      .then((data) => {
        if (!cancelled) setRewards(data);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [qrToken, loyaltyCustomer?.id, refreshKey]);

  if (!loyaltyCustomer || !rewards || !rewards.is_enabled) {
    return null;
  }

  const txs = rewards.transactions || [];

  return (
    <section className="no-print rounded-2xl border border-amber-200 bg-gradient-to-br from-amber-50/80 to-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-amber-100 text-amber-700">
            <Award className="h-4 w-4" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-slate-900">
              SmartDine Reward Points • {loyaltyCustomer.full_name}
            </h3>
            <p className="text-[11px] text-slate-500">
              Earn {rewards.config?.points_per_100_rupees} pts per ₹100 paid • 1 pt ={" "}
              {formatCurrency(rewards.config?.point_value_rupees || 1)}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setShowHistory((v) => !v)}
          className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-white px-2.5 py-1 text-xs font-semibold text-amber-900 hover:bg-amber-50"
        >
          <History className="h-3.5 w-3.5" />
          History ({txs.length})
          {showHistory ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
        </button>
      </div>

      <div className="mt-3 grid grid-cols-3 gap-2.5 text-center">
        <div className="rounded-xl border border-amber-200 bg-white p-2.5">
          <p className="text-[11px] font-medium text-slate-500">Available Points</p>
          <p className="mt-0.5 flex items-center justify-center gap-1 text-base font-extrabold text-amber-700">
            <Coins className="h-4 w-4" />
            {rewards.available_points}
          </p>
          <p className="text-[10px] font-semibold text-emerald-700">
            Worth {formatCurrency(rewards.available_rupee_value)}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-2.5">
          <p className="text-[11px] font-medium text-slate-500">Total Earned</p>
          <p className="mt-0.5 text-base font-bold text-emerald-700">
            {rewards.earned_points}
          </p>
          <p className="text-[10px] text-slate-400">Paid orders only</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-2.5">
          <p className="text-[11px] font-medium text-slate-500">Redeemed</p>
          <p className="mt-0.5 text-base font-bold text-indigo-700">
            {rewards.redeemed_points}
          </p>
          {rewards.expired_points > 0 ? (
            <p className="text-[10px] text-rose-600">{rewards.expired_points} expired</p>
          ) : (
            <p className="text-[10px] text-slate-400">
              Min {rewards.config?.min_redemption_points} pts
            </p>
          )}
        </div>
      </div>

      {rewards.next_expiry_at && (
        <p className="mt-2 text-[11px] text-amber-800">
          Next points batch expires on{" "}
          <strong>{new Date(rewards.next_expiry_at).toLocaleDateString()}</strong>.
        </p>
      )}

      {showHistory && (
        <div className="mt-3 overflow-x-auto rounded-xl border border-amber-100 bg-white p-2.5">
          {txs.length === 0 ? (
            <p className="py-3 text-center text-xs text-slate-400">
              Complete a paid order to earn your first SmartDine reward points!
            </p>
          ) : (
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[10px] uppercase text-slate-500">
                  <th className="py-1.5 pr-2">Type</th>
                  <th className="py-1.5 pr-2">Points</th>
                  <th className="py-1.5 pr-2">Value</th>
                  <th className="py-1.5 pr-2">Reference</th>
                  <th className="py-1.5">Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {txs.map((tx) => (
                  <tr key={tx.id}>
                    <td className="py-1.5 pr-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          TX_BADGE[tx.transaction_type] || "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {tx.transaction_type}
                      </span>
                    </td>
                    <td
                      className={`py-1.5 pr-2 font-bold ${
                        tx.points_delta >= 0 ? "text-emerald-700" : "text-rose-700"
                      }`}
                    >
                      {tx.points_delta >= 0 ? `+${tx.points_delta}` : tx.points_delta}
                    </td>
                    <td className="py-1.5 pr-2 text-slate-600">
                      {formatCurrency(tx.rupee_value)}
                    </td>
                    <td className="py-1.5 pr-2 font-mono text-[11px] text-slate-600">
                      {tx.invoice_number || tx.order_number || "-"}
                    </td>
                    <td className="py-1.5 text-[11px] text-slate-500">
                      {new Date(tx.created_at).toLocaleDateString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
