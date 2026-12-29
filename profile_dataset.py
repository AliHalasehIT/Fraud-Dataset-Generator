# [NEW] whole file - not part of the original Sparkov (Sparkov stops after writing the chunk files)
"""Profile the final dataset and make the figures and tables for Chapter 5.

Usage:  py profile_dataset.py data          (reads data/final/, writes data/final/figures and data/final/tables)
Needs:  py -m pip install pandas matplotlib
"""
import os, sys
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as md

folder = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "data", "final")
FIG = os.path.join(folder, "figures"); TAB = os.path.join(folder, "tables")
os.makedirs(FIG, exist_ok=True); os.makedirs(TAB, exist_ok=True)

CAL = {"Ramadan": ("2025-03-01", "2025-03-29"), "Eid al-Fitr": ("2025-03-30", "2025-04-02"),
       "Eid al-Adha": ("2025-06-06", "2025-06-09")}
LEGIT, FRAUD = "#9a9a9a", "#1C4D8D"
TYPE_COL = {"card_stolen_generic": "#0F2854", "smishing_card_testing": "#1C4D8D",
            "impersonation_otp": "#4988C4", "sequential_stolen_card": "#BDE8F5"}
NICE = {"card_stolen_generic": "Generic stolen card (Sparkov)", "smishing_card_testing": "Smishing / card testing",
        "impersonation_otp": "Impersonation and OTP theft", "sequential_stolen_card": "Sequential stolen card"}
import matplotlib.font_manager as fm
fm.fontManager.addfont(r"C:\Users\Ali\Downloads\Helvetica.ttf")   # ← your Helvetica file
plt.rcParams.update({"font.size": 12, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "grid.color": "#e6e6e6", "axes.axisbelow": True, "font.sans-serif": ["Helvetica", "Arial"]})

def save(fig, name):
    fig.tight_layout(); fig.savefig(os.path.join(FIG, name), dpi=200); plt.close(fig); print("saved", name)

def to_ts(col):
    """Times can be saved as text ('2025-01-01 00:12:00') or as nanosecond numbers; read both, blanks -> NaT."""
    s = col.fillna("").astype(str).str.strip()
    out = pd.Series(pd.NaT, index=col.index, dtype="datetime64[ns]")
    num = s.str.fullmatch(r"\d+")
    txt = ~num & (s != "") & (s.str.lower() != "nan")
    if num.any():
        out[num] = pd.to_datetime(s[num].astype("int64"), unit="ns")
    if txt.any():
        out[txt] = pd.to_datetime(s[txt], format="mixed")
    return out

#load
print("loading ...")
tx = pd.read_csv(os.path.join(folder, "transactions.csv"), low_memory=False,
                 dtype={"customer_id": str, "merchant_id": str, "payee_id": str, "scenario_id": str, "fraud_type": str,
                        "lookalike_type": str, "device_id": str, "ip_country": str})
tx["ts"], tx["report_ts"] = to_ts(tx["ts"]), to_ts(tx["report_ts"])
ev = pd.read_csv(os.path.join(folder, "account_events.csv"), dtype=str)
ev["ts"] = to_ts(ev["ts"])
f = tx[tx.is_fraud == 1]
print(f"{len(tx):,} transactions, {len(f):,} fraud rows")

#tables
summary = f.groupby("fraud_type").agg(cases=("scenario_id", "nunique"), rows=("txn_id", "size"),
                                      median_amount_jod=("amount_jod", "median"), total_jod=("amount_jod", "sum")).round(1)
summary["rows_per_case"] = (summary.rows / summary.cases).round(1)
summary.to_csv(os.path.join(TAB, "fraud_summary.csv"))
tx.lookalike_type.value_counts().rename("rows").to_csv(os.path.join(TAB, "lookalikes.csv"))
tx.groupby(["txn_type", "channel"]).size().rename("rows").to_csv(os.path.join(TAB, "types_channels.csv"))
sp = tx.groupby("split").agg(rows=("txn_id", "size"), fraud=("is_fraud", "sum"), start=("ts", "min"), end=("ts", "max"))
sp["fraud_rate_pct"] = (100 * sp.fraud / sp.rows).round(3); sp.to_csv(os.path.join(TAB, "split.csv"))
cust = pd.read_csv(os.path.join(folder, "customers.csv"), dtype=str)
cust.groupby("country").size().rename("customers").to_csv(os.path.join(TAB, "customers_by_country.csv"))

# Figure1 daily volume with seasons
d = tx.set_index("ts").resample("D").size()
fig, ax = plt.subplots(figsize=(9, 3.2))
for lab, (a, b) in CAL.items():
    ax.axvspan(pd.Timestamp(a), pd.Timestamp(b) + pd.Timedelta(days=1), color="#efefef" if lab == "Ramadan" else "#d9d9d9", zorder=0)
    ax.text(pd.Timestamp(a), d.max() * 1.03, lab, fontsize=8, color="#444444")
ax.plot(d.index, d.values, color=FRAUD, lw=1.3)
ax.set_ylabel("Transactions per day"); ax.set_ylim(0, d.max() * 1.14); ax.xaxis.set_major_formatter(md.DateFormatter("%b"))
save(fig, "fig5_1_daily_volume.png")

#Figure2 types and channels
fig, axs = plt.subplots(1, 2, figsize=(9, 3))
for ax, s, t in ((axs[0], tx.txn_type.value_counts().sort_values(), "By transaction type"),
                 (axs[1], tx.channel.value_counts().sort_values(), "By channel")):
    ax.barh(s.index, s.values, color=FRAUD, height=.6)
    for y, v in enumerate(s.values):
        ax.text(v, y, f" {v:,}", va="center", fontsize=8)
    ax.set_xscale("log"); ax.set_xlim(1e3, s.max() * 8); ax.set_title(t, fontsize=10, loc="left"); ax.grid(axis="y", visible=False)
save(fig, "fig5_2_types_channels.png")

#Figure3 fraud by type
agg = summary.reindex([k for k in TYPE_COL if k in summary.index])
fig, axs = plt.subplots(1, 2, figsize=(9, 2.8))
for ax, col, t in ((axs[0], "cases", "Fraud cases (scenarios)"), (axs[1], "rows", "Fraud transactions")):
    ax.barh([NICE[i] for i in agg.index], agg[col], color=[TYPE_COL[i] for i in agg.index], height=.6)
    for y, v in enumerate(agg[col]):
        ax.text(v, y, f" {int(v)}", va="center", fontsize=8)
    ax.set_title(t, fontsize=10, loc="left"); ax.invert_yaxis(); ax.grid(axis="y", visible=False)
axs[1].set_yticklabels([])
save(fig, "fig5_3_fraud_by_type.png")

#Figure4 amount and hour, fraud vs legitimate
lg = tx[(tx.is_fraud == 0) & (tx.txn_type != "salary_in")]
fig, axs = plt.subplots(1, 2, figsize=(9, 3))
bins = np.logspace(-1, 4, 50)
# % of transactions per bin (not "density": with log-width bins density makes large amounts look tiny)
axs[0].hist(lg.amount_jod.clip(lower=.1), bins=bins, weights=np.full(len(lg), 100 / len(lg)), color=LEGIT, alpha=.8, label="Legitimate")
axs[0].hist(f.amount_jod.clip(lower=.1), bins=bins, weights=np.full(len(f), 100 / len(f)), color=FRAUD, alpha=.7, label="Fraud")
axs[0].set_xscale("log"); axs[0].set_xlabel("Amount (JOD equivalent, log scale)"); axs[0].set_ylabel("% of transactions"); axs[0].legend(frameon=False)
h0 = lg.ts.dt.hour.value_counts(normalize=True).reindex(range(24), fill_value=0)
h1 = f.ts.dt.hour.value_counts(normalize=True).reindex(range(24), fill_value=0)
axs[1].plot(h0.index, h0.values * 100, color=LEGIT, lw=2, label="Legitimate")
axs[1].plot(h1.index, h1.values * 100, color=FRAUD, lw=2, label="Fraud")
axs[1].set_xlabel("Hour of day"); axs[1].set_ylabel("% of transactions"); axs[1].set_xticks(range(0, 24, 3)); axs[1].legend(frameon=False)
save(fig, "fig5_4_amount_hour.png")

#Figure5 one smishing case: dormancy then attack
sms = f[f.fraud_type == "smishing_card_testing"]
with_test = sms.groupby("scenario_id").amount_jod.min() < 3
cand = sms[sms.scenario_id.isin(with_test[with_test].index)]
sid = (cand if len(cand) else sms).groupby("scenario_id").size().idxmax()
case = f[f.scenario_id == sid].sort_values("ts"); cid = case.customer_id.iloc[0]
card = tx[(tx.customer_id == cid) & tx.txn_type.isin(["card_purchase", "atm_withdrawal"]) &
          (tx.ts > case.ts.min() - pd.Timedelta(days=120)) & (tx.ts <= case.ts.max()) & (tx.is_fraud == 0)]
fig, axs = plt.subplots(1, 2, figsize=(10, 3.4), gridspec_kw={"width_ratios": [1.5, 1]})
axs[0].scatter(card.ts, card.amount_jod, s=10, color=LEGIT, label="Card use by the customer")
axs[0].scatter(case.ts, case.amount_jod, s=24, color=FRAUD, label="Smishing attack", zorder=3)
if len(card):
    last = card.ts.max(); axs[0].axvspan(last, case.ts.min(), color="#eeeeee", zorder=0)
    axs[0].text(last + (case.ts.min() - last) / 2, max(case.amount_jod.max(), card.amount_jod.max()) * .85,
                f"card unused\n{(case.ts.min() - last).days} days", ha="center", fontsize=8, color="#444444")
axs[0].set_ylabel("Amount (JOD)"); axs[0].legend(frameon=False, fontsize=8, loc="upper left")
axs[0].xaxis.set_major_formatter(md.DateFormatter("%d %b")); axs[0].set_title(f"{sid}: 120 days of card activity", fontsize=10, loc="left")
mins = (case.ts - case.ts.min()).dt.total_seconds() / 60
axs[1].bar(mins, case.amount_jod, width=.9, color=FRAUD)
for i, (x, a) in enumerate(zip(mins, case.amount_jod)):
    axs[1].text(x, a + (case.amount_jod.max() * .04 if a < 50 and i % 2 else 0), f"{a:.1f}", ha="center", va="bottom", fontsize=7)
axs[1].set_xlabel("Minutes after the first charge"); axs[1].set_ylabel("Amount (JOD)")
axs[1].set_title("The attack, minute by minute", fontsize=10, loc="left")
save(fig, "fig5_5_smishing_case.png")
case.to_csv(os.path.join(TAB, "example_smishing_case.csv"), index=False)

#Figure6 one impersonation case: balance drained after password reset
otp = f[f.fraud_type == "impersonation_otp"]
sid2 = otp.groupby("scenario_id").size().idxmax()
case2 = f[f.scenario_id == sid2].sort_values("ts"); cid2 = case2.customer_id.iloc[0]
rs = ev[(ev.scenario_id == sid2) & (ev.event_type == "password_reset")].ts
rs = rs.iloc[0] if len(rs) else case2.ts.min() - pd.Timedelta(minutes=10)
win = tx[(tx.customer_id == cid2) & tx.ts.between(rs - pd.Timedelta(hours=2), case2.ts.max() + pd.Timedelta(hours=2))].sort_values("ts")
after = win.balance_before - np.where(win.txn_type == "salary_in", -win.amount, win.amount)
fig, axs = plt.subplots(1, 2, figsize=(10, 3.2))
axs[0].step([rs - pd.Timedelta(hours=2)] + list(win.ts), [win.balance_before.iloc[0]] + list(after), where="post", color="#555555", lw=1.6)
axs[0].axvline(rs, color="#91C6BC", lw=1.2, ls="--")
axs[0].scatter(case2.ts, case2.balance_before - case2.amount, color=FRAUD, s=24, zorder=3, label="Transfer to new payee")
axs[0].text(rs, axs[0].get_ylim()[1], " password reset", fontsize=8, va="top", color="#444444")
axs[0].set_ylabel(f"Balance ({case2.currency.iloc[0]})"); axs[0].legend(frameon=False, fontsize=8, loc="lower left")
axs[0].xaxis.set_major_formatter(md.DateFormatter("%H:%M")); axs[0].set_title(f"{sid2}: account balance", fontsize=10, loc="left")
axs[1].bar((case2.ts - rs).dt.total_seconds() / 60, case2.amount, width=1.2, color=FRAUD)
axs[1].set_xlabel("Minutes after the password reset"); axs[1].set_ylabel(f"Amount ({case2.currency.iloc[0]})")
axs[1].set_title(f"Transfers to payee {case2.payee_id.iloc[0]} (never paid before)", fontsize=10, loc="left")
save(fig, "fig5_6_impersonation_case.png")
case2.to_csv(os.path.join(TAB, "example_impersonation_case.csv"), index=False)

#Figure7 label delay
rep = f.groupby("scenario_id").agg(t=("ts", "max"), r=("report_ts", "first"), ft=("fraud_type", "first"))
rep["days"] = (rep.r - rep.t).dt.total_seconds() / 86400
order = [k for k in TYPE_COL if k in rep.ft.values]
fig, ax = plt.subplots(figsize=(7, 2.8))
data = [rep[rep.ft == k].days for k in order]
style = dict(widths=.5, patch_artist=True, boxprops=dict(facecolor="#eaf2fc"), medianprops=dict(color=FRAUD, lw=2))
try:
    ax.boxplot(data, orientation="horizontal", **style)      # matplotlib 3.10+
except TypeError:
    ax.boxplot(data, vert=False, **style)                    # older matplotlib
ax.set_yticks(range(1, len(order) + 1)); ax.set_yticklabels([NICE[k] for k in order])
ax.set_xlabel("Days from the fraud to the report (label delay)"); ax.grid(axis="y", visible=False)
save(fig, "fig5_7_label_delay.png")

#Figure8 Appendix C signals: fraud vs legitimate
print("computing Appendix C signals (takes a minute) ...")
s = tx.sort_values(["customer_id", "ts"]).copy()
g = s.groupby("customer_id")
card = s.txn_type.isin(["card_purchase", "atm_withdrawal"])
prev_card_ts = s.ts.where(card).groupby(s.customer_id).shift(1).groupby(s.customer_id).ffill()
s["days_card_unused"] = np.where(card, (s.ts - prev_card_ts).dt.total_seconds() / 86400, np.nan)
prev_amt = s.amount_jod.where(card).groupby(s.customer_id).shift(1)
gap_min = (s.ts - s.ts.where(card).groupby(s.customer_id).shift(1)).dt.total_seconds() / 60
s["small_then_large"] = (card & (prev_amt < 3) & (s.amount_jod > 50) & (gap_min <= 30)).astype(int)

def distinct_30(df):                     # different online merchants in the last 30 minutes
    out = np.zeros(len(df)); ts = df.ts.values; mid = df.merchant_id.values; on = (df.channel == "online").values; j = 0
    for i in range(len(df)):
        while ts[j] < ts[i] - np.timedelta64(30, "m"):
            j += 1
        out[i] = len(set(mid[j:i + 1][on[j:i + 1]])) if on[i] else 0
    return pd.Series(out, index=df.index)
s["merchants_30min"] = g[["ts", "merchant_id", "channel"]].apply(distinct_30).reset_index(level=0, drop=True)

t = s.txn_type == "transfer_out"
seen = s[t].groupby(["customer_id", "payee_id"]).cumcount()
s["first_time_payee"] = np.nan; s.loc[seen.index, "first_time_payee"] = (seen == 0).astype(int)
pr = ev[ev.event_type == "password_reset"][["customer_id", "ts"]].rename(columns={"ts": "reset_ts"}).sort_values("reset_ts")
pr["reset_ts"] = pr.reset_ts.astype(s.ts.dtype)
m = pd.merge_asof(s[["customer_id", "ts"]].reset_index().sort_values("ts"), pr, left_on="ts", right_on="reset_ts",
                  by="customer_id", direction="backward").set_index("index")
s["min_since_pwd_reset"] = ((s.ts - m.reset_ts.reindex(s.index)).dt.total_seconds() / 60).where(t)

def out_1h(df):                          # money sent out by transfers in the last 60 minutes
    x = df.set_index("ts")
    return pd.Series(x.amount.where(x.txn_type.eq("transfer_out"), 0).rolling("60min").sum().values, index=df.index)
s["out_1h"] = g[["ts", "amount", "txn_type"]].apply(out_1h).reset_index(level=0, drop=True)
start_bal = s.balance_before + s.out_1h - np.where(t, s.amount, 0)
s["share_balance_out_1h"] = np.where(t, s.out_1h / start_bal.clip(lower=1), np.nan)
last_fuel = s.ts.where(s.category == "gas_transport").groupby(s.customer_id).ffill()
s["atm_within_1h_of_fuel"] = ((s.txn_type == "atm_withdrawal") & ((s.ts - last_fuel).dt.total_seconds() <= 3600)).astype(int)

# Each signal is measured the way it would be used:
#   fraud      -> % of fraud CASES where the signal fires on at least one of the case's transactions
#   legitimate -> % of legitimate transactions of the same kind where it fires (= false alarms)
items = [("days_card_unused", "Card unused for more than 14 days (smishing)", "smishing_card_testing", lambda x: x > 14, "first", "online"),
         ("merchants_30min", "3+ different online merchants in 30 min (smishing)", "smishing_card_testing", lambda x: x >= 3, "any", "online"),
         ("small_then_large", "Small charge then large within 30 min (smishing)", "smishing_card_testing", lambda x: x == 1, "any", "online"),
         ("first_time_payee", "Transfer to a payee never paid before (impersonation)", "impersonation_otp", lambda x: x == 1, "any", "transfer"),
         ("min_since_pwd_reset", "Password reset in the last 2 hours (impersonation)", "impersonation_otp", lambda x: x <= 120, "any", "transfer"),
         ("share_balance_out_1h", "Over 50% of balance sent out in 1 hour (impersonation)", "impersonation_otp", lambda x: x > .5, "any", "transfer"),
         ("atm_within_1h_of_fuel", "ATM within 1 hour of a fuel purchase (sequential)", "sequential_stolen_card", lambda x: x == 1, "any", "atm")]
KIND = {"online": lambda d: d[d.channel == "online"], "transfer": lambda d: d[d.txn_type == "transfer_out"],
        "atm": lambda d: d[d.txn_type == "atm_withdrawal"]}
rows = []
for col, lab, ft, cond, how, kind in items:
    fr = s[s.fraud_type == ft]
    if how == "first":                                   # only the first transaction of each case
        fr = fr[fr.scenario_step == fr.groupby("scenario_id").scenario_step.transform("min")]
    else:
        fr = KIND[kind](fr)
    hit = cond(fr[col]).groupby(fr.scenario_id).any()
    base = KIND[kind](s[s.is_fraud == 0])
    rows.append(dict(signal=lab, fraud_cases_pct=round(100 * hit.mean(), 1), cases=int(hit.size),
                     legit_txn_pct=round(100 * cond(base[col]).mean(), 2)))
sig = pd.DataFrame(rows); sig.to_csv(os.path.join(TAB, "signals_fraud_vs_legit.csv"), index=False); print(sig.to_string())
fig, ax = plt.subplots(figsize=(9, 4.4)); y = np.arange(len(sig))
ax.barh(y - .18, sig.fraud_cases_pct, height=.34, color=FRAUD, label="Fraud cases where the signal appears")
ax.barh(y + .18, sig.legit_txn_pct, height=.34, color=LEGIT, label="Legitimate transactions where it appears (false alarms)")
for i, (a, b) in enumerate(zip(sig.fraud_cases_pct, sig.legit_txn_pct)):
    ax.text(a + 1, i - .18, f"{a:.0f}%", va="center", fontsize=8); ax.text(b + 1, i + .18, f"{b:.1f}%", va="center", fontsize=8)
ax.set_yticks(y); ax.set_yticklabels([i[1].replace(" (", "\n(") for i in items], fontsize=8); ax.invert_yaxis(); ax.set_xlim(0, 115)
ax.set_xlabel("%"); ax.grid(axis="y", visible=False)
ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(.5, -.14), ncol=1)
save(fig, "fig5_8_signals.png")
print(f"\nfigures in {FIG}\ntables in {TAB}")
