#apply_regional_profiles.py
#Changes every spending profile to a Fri/Sat weekend and regional seasons (2025 dates)
import json, glob

WEEK = {"monday": 90, "tuesday": 90, "wednesday": 100, "thursday": 160,
        "friday": 150, "saturday": 140, "sunday": 100}

SEASONS = {   # weight 100 = a normal day, 200 = twice as busy
    "post_holidays":  {"start_date (MM-DD)": "01-01", "end_date (MM-DD)": "02-28", "weight": 90},
    "ramadan":        {"start_date (MM-DD)": "03-01", "end_date (MM-DD)": "03-29", "weight": 140},
    "eid_al_fitr":    {"start_date (MM-DD)": "03-30", "end_date (MM-DD)": "04-02", "weight": 220},
    "pre_eid_adha":   {"start_date (MM-DD)": "05-28", "end_date (MM-DD)": "06-05", "weight": 150},
    "eid_al_adha":    {"start_date (MM-DD)": "06-06", "end_date (MM-DD)": "06-09", "weight": 200},
    "summer":         {"start_date (MM-DD)": "06-10", "end_date (MM-DD)": "08-20", "weight": 125},
    "back_to_school": {"start_date (MM-DD)": "08-21", "end_date (MM-DD)": "09-10", "weight": 160},
    "christmas_newyear": {"start_date (MM-DD)": "12-15", "end_date (MM-DD)": "12-31", "weight": 130}
}

for path in glob.glob("profiles/*.json"):
    if path.endswith(("main_config.json", "template.json")):
        continue
    with open(path) as f:
        prof = json.load(f)
    prof["date_wt"]["day_of_week"] = WEEK
    prof["date_wt"]["time_of_year"] = SEASONS
    with open(path, "w") as f:
        json.dump(prof, f, indent=2)
    print("updated", path)