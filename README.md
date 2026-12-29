# Regional fraud dataset generator (Jordan / KSA / UAE)

Graduation project: real-time, explainable fraud detection (with ProgressSoft).
Team: Ali Halaseh, Nicole Shihadeh, Mahmoud Al Kalha. Supervisor: Dr. Serin Atiani.

This repository generates the synthetic transaction dataset used in Chapter 5. It is a modified version of the
[Sparkov Data Generation](https://github.com/namebrandon/Sparkov_Data_Generation) tool by Brandon Harris (MIT licence).

## What we changed
- Customers live in Jordan, Saudi Arabia and the UAE, pay in JOD / SAR / AED, and spend at regional levels.
- Personal data (SSN, card number, names, street, job) removed; card token and BIN instead (PCI DSS).
- Fri/Sat weekend, Ramadan, Eid al-Fitr, Eid al-Adha and Hajj in the spending calendar.
- Salary, rent and family transfers (CliQ / sarie / Aani), remittances and ATM withdrawals.
- Legitimate behaviour that looks like fraud: salary-day, Eid and Ramadan-night shopping, travel, Hajj, new phone.
- Three fraud scenarios from Appendix C of our SRS: smishing card testing, impersonation / OTP theft,
  sequential stolen-card use.
- Merge step: running balance, label delay (report date), time split with gaps, checks, Chapter 5 figures.

Every change in the code is marked `# [NEW]`, `# [CHANGED]` or `# [REMOVED]`.

## How to run
1. Install Python 3 and the libraries: `py -m pip install faker numpy pandas matplotlib notebook`
2. Start Jupyter in this folder: `py -m notebook`
3. Open the notebooks in order:

| Notebook | What it does |
|---|---|
| `01_how_the_generator_works.ipynb` | follows one customer through every step of the generator |
| `02_generate_dataset.ipynb` | generates the full dataset (1,000 customers, 2025), merges it and makes the figures |
| `03_merge_and_label.ipynb` | the merge step, cell by cell (optional) |


The run is seeded, so the same settings always give the same dataset. The output goes to `data/final/`
(`transactions.csv`, `account_events.csv`, `customers.csv`, `figures/`, `tables/`). The generated data is not
in this repository because of its size so run notebook 02 to create it.
