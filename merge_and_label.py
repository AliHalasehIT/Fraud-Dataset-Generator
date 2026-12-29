# [NEW] whole file - not part of the original Sparkov (Sparkov stops after writing the chunk files)
"""Part 5 - merge the generator's chunk files into the final dataset.

Usage:  py merge_and_label.py <folder>       for example  py merge_and_label.py data

1. reads every chunk file in <folder> (not customers.csv) and joins them
2. sorts by time and gives every row a clean txn_id
3. moves the account events (txn_type starting with "event_") into account_events.csv
4. computes the running balance of every account (balance_before)
5. adds report_ts to every fraud case: label delay (REQ-ML-019)
6. adds a time-based split: 70% train / 10% valid / 20% test with 7-day gaps (REQ-ML-011)
7. prints integrity checks for Chapter 5
Output: transactions.csv, account_events.csv, customers.csv
"""
import sys, glob, os
import numpy as np
import pandas as pd

folder = sys.argv[1] if len(sys.argv) > 1 else "data"
out = os.path.join(folder, "final")
os.makedirs(out, exist_ok=True)
rng = np.random.default_rng(42)

REPORT_DELAY_DAYS = {"smishing_card_testing": (1, 30), "impersonation_otp": (0, 3),
                     "sequential_stolen_card": (0, 7), "card_stolen_generic": (1, 30)}
SPLIT = {"train": 0.70, "valid": 0.10, "gap_days": 7}

# 1) read and join all chunk files
def is_chunk(f):
    """Only the generator's transaction files: they start with the header 'customer_id|...|txn_id'.
    (Skips customers.csv and other files such as Sparkov's own data/merchants.csv.)"""
    if os.path.basename(f) == "customers.csv" or os.path.getsize(f) == 0:
        return False
    with open(f) as fh:
        head = fh.readline()
    return head.startswith("customer_id|") and "|txn_id|" in head

files = [f for f in glob.glob(os.path.join(folder, "*.csv")) if is_chunk(f)]
parts = [pd.read_csv(f, sep="|", dtype=str, keep_default_na=False) for f in files]
df = pd.concat([p for p in parts if len(p)], ignore_index=True)
print(f"read {len(files)} chunk files, {len(df):,} rows")

# 2) types, time order and clean IDs
df["ts"] = pd.to_datetime(df["trans_date"] + " " + df["trans_time"])
for col in ("amount", "amount_usd", "amount_jod"):
    df[col] = df[col].astype(float)
df["is_fraud"] = df["is_fraud"].astype(int)
df = df.sort_values(["ts", "customer_id"]).reset_index(drop=True)
df = df.drop(columns=["txn_id", "unix_time", "profile", "gender", "dob"], errors="ignore")
df.insert(0, "txn_id", [f"T{i:08d}" for i in range(1, len(df) + 1)])

# 3) account events go to their own table
is_event = df["txn_type"].str.startswith("event_")
events = df.loc[is_event, ["txn_id", "ts", "customer_id", "account_id", "txn_type", "device_id", "ip_country",
                           "is_fraud", "fraud_type", "scenario_id", "scenario_step", "lookalike_type"]].copy()
events = events.rename(columns={"txn_id": "event_id", "txn_type": "event_type"})
events["event_type"] = events["event_type"].str.replace("event_", "", regex=False)
tx = df.loc[~is_event].copy()

# 4) running balance per account (opening balance = 2 salaries)
def add_balance(tx):
    flow = np.where(tx["txn_type"] == "salary_in", tx["amount"], -tx["amount"])
    first_salary = tx[tx["txn_type"] == "salary_in"].groupby("account_id")["amount"].first()
    opening = tx["account_id"].map(first_salary).fillna(0) * 2
    cum = pd.Series(flow, index=tx.index).groupby(tx["account_id"]).cumsum()
    tx["balance_before"] = (opening + cum - flow).round(2)
    return tx

tx = add_balance(tx)

# 4b) impersonation: the generator does not know the real balance, so it guessed the amounts from the salary.
#     Now that the real balance is known, rescale each case so it moves 60-95% of the balance the victim had
#     just before the first transfer (Appendix C: "most of the balance moved out within an hour").
otp = tx[(tx.fraud_type == "impersonation_otp") & (tx.txn_type == "transfer_out")]
for sid, g in otp.groupby("scenario_id"):
    bal = g.sort_values("ts").balance_before.iloc[0]
    if bal <= 0:
        continue
    scale = bal * rng.uniform(.60, .95) / g.amount.sum()
    for col in ("amount", "amount_usd", "amount_jod"):
        tx.loc[g.index, col] = (tx.loc[g.index, col] * scale).round(2)
tx = add_balance(tx)

# 5) label delay: every fraud case is reported some days after its last transaction
report = {}
fraud_all = pd.concat([tx[tx.is_fraud == 1][["scenario_id", "fraud_type", "ts"]],
                       events[events.is_fraud == 1][["scenario_id", "fraud_type", "ts"]]])
for sid, g in fraud_all.groupby("scenario_id"):
    lo, hi = REPORT_DELAY_DAYS.get(g.fraud_type.iloc[0], (1, 30))
    report[sid] = g.ts.max() + pd.Timedelta(days=float(rng.uniform(lo, hi)))
tx["report_ts"] = tx["scenario_id"].map(report)
events["report_ts"] = events["scenario_id"].map(report)

# 6) time split with gaps equal to the label delay
t0, t1 = tx.ts.min(), tx.ts.max()
span, gap = t1 - t0, pd.Timedelta(days=SPLIT["gap_days"])
train_end = t0 + span * SPLIT["train"]
valid_end = train_end + span * SPLIT["valid"]
tx["split"] = np.select([tx.ts < train_end,
                         (tx.ts >= train_end + gap) & (tx.ts < valid_end),
                         tx.ts >= valid_end + gap],
                        ["train", "valid", "test"], "gap")

# save
def as_text(d):
    """Write times as '2025-01-01 00:12:00' (not as nanosecond numbers)."""
    d = d.copy()
    for c in ("ts", "report_ts"):
        d[c] = pd.to_datetime(d[c]).dt.strftime("%Y-%m-%d %H:%M:%S")
    return d

as_text(tx).to_csv(os.path.join(out, "transactions.csv"), index=False)
as_text(events).to_csv(os.path.join(out, "account_events.csv"), index=False)
cust = pd.read_csv(os.path.join(folder, "customers.csv"), sep="|", dtype=str)
cust.to_csv(os.path.join(out, "customers.csv"), index=False)

# 7) checks for Chapter 5
f = tx[tx.is_fraud == 1]
print("\n===== DATASET SUMMARY =====")
print(f"transactions:        {len(tx):,}")
print(f"account events:      {len(events):,}")
print(f"customers:           {tx.customer_id.nunique():,}  (in customers.csv: {len(cust):,})")
print(f"period:              {t0.date()} to {t1.date()}")
print(f"fraud rows:          {len(f):,}   fraud rate: {len(f) / len(tx):.3%}   (must be < 1%)")
print("\ntransaction types:")
print(tx.txn_type.value_counts().to_string())
print("\nfraud by type (cases = scenarios):")
summary = f.groupby("fraud_type").agg(cases=("scenario_id", "nunique"), rows=("txn_id", "size"),
                                       median_amount_jod=("amount_jod", "median")).round(1)
print(summary.to_string())
print("\nlook-alikes (legitimate behaviour that looks like fraud):")
print(tx[tx.lookalike_type != ""].lookalike_type.value_counts().to_string())
print("\nchecks:")
print(" sorted by time:                    ", bool(tx.ts.is_monotonic_increasing))
print(" unique txn_id:                     ", bool(tx.txn_id.is_unique))
print(" every fraud row has type + id:     ", bool((f.fraud_type != "").all() and (f.scenario_id != "").all()))
print(" no legit row has a fraud type:     ", bool((tx.loc[tx.is_fraud == 0, "fraud_type"] == "").all()))
print(" every report date after the fraud: ", bool((f.report_ts > f.ts).all()))
print(f" share of negative balances:         {(tx.balance_before < 0).mean():.2%}")
print("\nsplit:")
sp = tx.groupby("split").agg(rows=("txn_id", "size"), fraud=("is_fraud", "sum"), start=("ts", "min"), end=("ts", "max"))
sp["fraud_rate_%"] = (100 * sp.fraud / sp.rows).round(3)
print(sp.to_string())
print(f"\nfiles written to {out}")
