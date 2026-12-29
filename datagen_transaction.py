# =====================================================================================
#  datagen_transaction.py  -  Sparkov transaction generator, adapted for Jordan / Saudi / UAE
#
#  How to read the change markers in this file:
#     # [NEW] ...              code we added (not in the original Sparkov)
#     # [CHANGED] ...          code we changed so the comment says what the original did
#     # [REMOVED] ...          original code we took out, and why
#     (lines with no marker are the original Sparkov code)
# =====================================================================================
import pathlib
import random
import sys
from datetime import timedelta, datetime
from faker import Faker
import argparse
from profile_weights import Profile
import json
import csv
# [NEW] zlib makes stable merchant IDs, numpy gives Poisson / Dirichlet random numbers
import zlib
import numpy as np

# [NEW] regional settings (simulation parameters) 
# The original Sparkov has no settings like these: everything was US, in USD.
USD_RATE = {"JO": 0.709, "SA": 3.75, "AE": 3.6725}   # 1 USD in local currency
JOD_PER_USD = 0.709
FOREIGN_ONLINE = ["US", "GB", "CN", "TR", "NL"]       # countries of foreign online shops
PAYDAY = {"JO": 25, "SA": 27, "AE": 28}                 # assumed salary day of the month
NETWORK = {"JO": "CliQ", "SA": "sarie", "AE": "Aani"}   # instant-payment network per country
SPEND_SCALE = {"JO": 0.12, "SA": 0.30, "AE": 0.40}      # Sparkov's US amounts -> regional spending levels
CAL = {"ramadan": ("2025-03-01", "2025-03-29"), "eid_adha": "2025-06-06", "hajj": "2025-06-04"}
ABROAD = {"TR": (41.0082, 28.9784), "EG": (30.0444, 31.2357), "GB": (51.5072, -0.1276), "FR": (48.8566, 2.3522),
          "AE": (25.2048, 55.2708), "SA": (24.7136, 46.6753), "JO": (31.9539, 35.9106)}
GENERIC_FRAUD_PCT = 10                    # % of customers who keep Sparkov's own one-day fraud
SCENARIO_PCT = {"smishing_card_testing": 18, "impersonation_otp": 12, "sequential_stolen_card": 9}
LEAKED_BINS = ["417821", "408120"]        # BIN batches stolen by a smishing kit (3x more victims)
ATTACKER_IP = ["GB", "US", "NL", "TR", "RO"]
# [END NEW] regional settings
from datagen_customer import headers


fake = Faker()
# [CHANGED] column list. The original had only 10 columns:
#   trans_num, trans_date, trans_time, unix_time, category, amt, is_fraud, merchant, merch_lat, merch_long
# We renamed trans_num -> txn_id and amt -> amount_usd, and added the regional, channel, device, payee
# and fraud-label columns our system needs (SRS REQ-INT-011, REQ-ML-018).
transaction_headers = [
    'txn_id', 'trans_date', 'trans_time', 'unix_time',
    'txn_type', 'channel', 'network', 'entry_mode', 'category',
    'amount_usd', 'amount', 'amount_jod',
    'merchant_id', 'merchant_name', 'merchant_country', 'terminal_id',
    'merch_lat', 'merch_long', 'device_id', 'ip_country',
    'payee_id', 'payee_country', 'purpose',
    'is_fraud', 'fraud_type', 'scenario_id', 'scenario_step', 'lookalike_type'
]

# read this only once / built a map of merchant per category for easy lookup
merchants = {}
with open('data/merchants.csv', 'r') as merchants_file:
    csv_reader = csv.reader(merchants_file, delimiter='|')
    # skip header
    csv_reader.__next__()
    for row in csv_reader:
        if merchants.get(row[0]) is None:
            merchants[row[0]] = []
        merchants[row[0]].append(row[1])


class Customer:
    def __init__(self, raw):
        self.raw = raw.strip().split('|')
        self.attrs = self.parse_customer(raw)
        self.fraud_dates = []
        # [NEW] filled in by plan_extras(): trip abroad, new phone, fraud scenario
        self.trip_dates, self.trip = set(), None
        self.new_device = None
        self.scenario, self.attack, self.dormant_dates = None, None, set()

    # [NEW] whole function
    # Decides, before any rows are written, whether this customer travels, gets a new phone,
    # or becomes a fraud victim (and when). The rows written later respect these decisions.
    def plan_extras(self, start_date, end_date):
        """Decide in advance: a trip abroad (15% of customers) and a new phone (30%)."""
        days = (end_date - start_date).days
        self.trip_dates, self.trip, self.new_device = set(), None, None
        if random.random() < 0.15 and days > 20:
            d0 = start_date + timedelta(days=random.randint(5, days - 12))
            n = random.randint(3, 10)
            dest = random.choice([c for c in ABROAD if c != self.attrs['country']])
            self.trip = (d0, n, dest)
            self.trip_dates = {(d0 + timedelta(days=i)).strftime('%Y-%m-%d') for i in range(n)}
        if random.random() < 0.30:
            d = start_date + timedelta(days=random.randint(0, days))
            self.new_device = (d.strftime('%Y-%m-%d'), f"DN{self.attrs['customer_id'][1:]}")

        # Appendix C fraud scenario: at most one per customer, decided before any purchases are written
        self.scenario, self.attack, self.dormant_dates = None, None, set()
        if days > 75:
            p_sms = SCENARIO_PCT['smishing_card_testing'] * (3 if self.attrs['card_bin'] in LEAKED_BINS else 1)
            p_otp = SCENARIO_PCT['impersonation_otp']
            p_seq = SCENARIO_PCT['sequential_stolen_card']
            r = random.random() * 100
            a = start_date + timedelta(days=random.randint(60, days - 2))
            if r < p_sms:
                self.scenario = 'smishing_card_testing'
                hour = random.choice([22, 23, 0, 1, 2]) if random.random() < .5 else random.randint(8, 21)
                self.attack = a + timedelta(hours=hour, minutes=random.randint(0, 59))
                dormant = random.randint(30, 75)                 # the card is not used for weeks before the attack
                self.dormant_dates = {(self.attack - timedelta(days=i)).strftime('%Y-%m-%d') for i in range(0, dormant + 1)}   # incl. the attack day itself
            elif r < p_sms + p_otp:
                self.scenario = 'impersonation_otp'
                self.attack = a + timedelta(hours=random.randint(9, 19), minutes=random.randint(0, 59))
            elif r < p_sms + p_otp + p_seq:
                self.scenario = 'sequential_stolen_card'
                hour = random.choice([22, 23, 0, 1, 2]) if random.random() < .6 else random.randint(10, 21)
                self.attack = a + timedelta(hours=hour, minutes=random.randint(0, 59))

    # [CHANGED] print_trans - rewritten.
    # The original: picked a merchant with random.sample, placed it within 1 degree (~110 km) of home
    # with fake.coordinate (a wider radius when "traveling", a feature that is switched off in Sparkov 1.0),
    # and printed the raw Sparkov tuple + merchant name + location. It had no channel, device, currency
    # or merchant ID.
    # [REMOVED] is_traveling / travel_max: Sparkov's own travel is disabled; we build trips in plan_extras().
    def print_trans(self, trans, is_fraud, fraud_dates):
        country = self.attrs['country']
        devices = self.attrs['devices'].split(';')
        cust_lat = float(self.attrs['lat'])
        cust_long = float(self.attrs['long'])

        for t in trans[0]:
            # t = [trans_num, date, time, unix_time, category, amt, is_fraud]
            # (original rule, unchanged: skip normal purchases on Sparkov's fraud days)
            if not ((is_fraud == 0 and t[1] not in fraud_dates) or is_fraud == 1):
                continue
            # [NEW] smishing victim: card unused for weeks before the attack
            if t[1] in self.dormant_dates:
                continue
            category = t[4]
            # [CHANGED] was the raw US amount (t[5]) so now scaled to regional spending levels
            amt_usd = float(t[5]) * SPEND_SCALE[country]

            # [NEW] channel: "_net" categories are online, travel is online 60% of the time
            online = category.endswith('_net') or (category == 'travel' and random.random() < 0.6)
            channel = 'online' if online else 'pos'
            # [NEW] customer is abroad: no in-store buying at home (no "two countries at once")
            if channel == 'pos' and t[1] in self.trip_dates:
                continue
            entry_mode = 'ecom' if online else random.choices(['chip', 'contactless', 'magstripe'], [42, 53, 5])[0]

            # [CHANGED] merchant. The original used the name as-is, which always starts with "fraud_"
            # (a Sparkov quirk, even for legitimate shops). We remove the prefix and add a stable merchant ID,
            # a merchant country (10% of online shops are abroad) and a terminal ID.
            name = random.choice(merchants[category]).replace('fraud_', '')
            merchant_id = 'M%08d' % (zlib.crc32(f"{name}|{country}".encode()) % 10**8)
            merchant_country = random.choice(FOREIGN_ONLINE) if (online and random.random() < 0.10) else country
            terminal_id = f"{merchant_id}_WEB" if online else f"{merchant_id}_T{random.randint(1, 3)}"

            # [CHANGED] location: the original radius was 1 degree (~110 km: other cities, even across a border)
            # now 0.25 degree (~25 km). Online shops have no physical location.
            if online:
                merch_lat, merch_long = '', ''
            else:
                merch_lat = f"{cust_lat + random.uniform(-0.25, 0.25):.6f}"
                merch_long = f"{cust_long + random.uniform(-0.25, 0.25):.6f}"

            # [NEW] device and IP country (online purchases only) so new phone and trip are respected
            device_id = (devices[0] if len(devices) == 1 or random.random() < 0.7 else devices[1]) if online else ''
            if online and self.new_device and t[1] >= self.new_device[0]:
                device_id = self.new_device[1]                    # after buying a new phone, it uses that one
            ip_country = (self.trip[2] if t[1] in self.trip_dates else country) if online else ''

            # [NEW] fraud labels for Sparkov's own fraud rows (our scenarios are written by print_scenario)
            fraud_flag = int(t[6])
            fraud_type = 'card_stolen_generic' if fraud_flag else ''
            scenario_id = f"GEN-{self.attrs['customer_id']}" if fraud_flag else ''

            # [CHANGED] the original printed: self.raw + t + [merchant, merch_lat, merch_long]
            row = [
                t[0], t[1], t[2], t[3],
                'card_purchase', channel, 'card', entry_mode, category,
                f"{amt_usd:.2f}", f"{amt_usd * USD_RATE[country]:.2f}", f"{amt_usd * JOD_PER_USD:.2f}",
                merchant_id, name, merchant_country, terminal_id,
                merch_lat, merch_long, device_id, ip_country,
                '', '', '',                                  # payee_id, payee_country, purpose (transfers only)
                str(fraud_flag), fraud_type, scenario_id, '', ''
            ]
            print("|".join(self.raw + row))

    # [NEW] whole function
    # Writes one row that is not a normal Sparkov purchase (salary, transfer, ATM, look-alike,
    # account event, fraud step) with exactly the same columns as print_trans.
    def emit(self, when, txn_type, channel, network, entry_mode, category, amount,
             payee_id='', payee_country='', purpose='', terminal_id='', lat='', lon='',
             device_id='', lookalike_type='', merchant_id='', merchant_name='', merchant_country='', ip_country=None,
             is_fraud=0, fraud_type='', scenario_id='', scenario_step=''):
        """Write one row that is not a normal Sparkov purchase, using the same columns."""
        country = self.attrs['country']
        usd = amount / USD_RATE[country]
        row = [
            '%032x' % random.getrandbits(128), when.strftime('%Y-%m-%d'), when.strftime('%H:%M:%S'),
            str(int(when.timestamp())),
            txn_type, channel, network, entry_mode, category,
            f"{usd:.2f}", f"{amount:.2f}", f"{usd * JOD_PER_USD:.2f}",
            merchant_id, merchant_name, merchant_country, terminal_id, lat, lon,
            device_id, (ip_country if ip_country is not None else (country if device_id else '')),
            payee_id, payee_country, purpose,
            str(is_fraud), fraud_type, scenario_id, str(scenario_step), lookalike_type
        ]
        print("|".join(self.raw + row))

    # [NEW] whole function 
    # Sparkov only makes card purchases. Our transfer-based fraud scenarios need a salary, transfers
    # to known people (CliQ / sarie / Aani), remittances abroad and ATM withdrawals.
    def print_account_activity(self, start_date, end_date, salary):
        """Monthly salary, rent and family transfers, remittances (expats) and ATM withdrawals."""
        country = self.attrs['country']
        cid = self.attrs['customer_id']
        devices = self.attrs['devices'].split(';')
        lat, lon = float(self.attrs['lat']), float(self.attrs['long'])
        payees = [f"P{cid[1:]}{j}" for j in range(random.randint(2, 5))]   # people this customer pays
        end = end_date + timedelta(days=1)

        month = datetime(start_date.year, start_date.month, 1)
        while month < end:
            def at(day, h0, h1):                                         # a random time on a day of this month
                return month + timedelta(days=day - 1, hours=random.randint(h0, h1 - 1),
                                         minutes=random.randint(0, 59), seconds=random.randint(0, 59))
            ok = lambda d: start_date <= d < end

            pay = at(PAYDAY[country], 6, 10)                               # salary
            if ok(pay):
                self.emit(pay, 'salary_in', 'payroll', 'payroll', '', 'salary', salary, purpose='salary')

            d = at(random.randint(1, 5), 9, 21)                            # rent to the first payee
            if ok(d):
                self.emit(d, 'transfer_out', 'instant_transfer', NETWORK[country], 'app', 'transfer',
                          round(salary * random.uniform(.12, .22)), payee_id=payees[0], payee_country=country,
                          purpose='rent', device_id=random.choice(devices))

            for _ in range(np.random.poisson(1.6)):                         # family / friends
                d = at(random.randint(1, 28), 8, 23)
                if ok(d):
                    self.emit(d, 'transfer_out', 'instant_transfer', NETWORK[country], 'app', 'transfer',
                              round(salary * random.uniform(.01, .06)), payee_id=random.choice(payees[1:]),
                              payee_country=country, purpose=random.choice(['family', 'friend', 'bill_split', 'gift']),
                              device_id=random.choice(devices))

            if self.attrs['is_expat'] == '1':                               # money sent home after payday
                d = pay + timedelta(hours=random.randint(2, 72))
                if ok(d):
                    self.emit(d, 'transfer_out', 'remittance', 'remittance', 'app', 'remittance',
                              round(salary * random.uniform(.15, .40)), payee_id=f"PX{cid[1:]}",
                              payee_country=self.attrs['expat_home'], purpose='family_support',
                              device_id=devices[0], lookalike_type='remittance_abroad')

            for _ in range(np.random.poisson(2.5)):                         # ATM withdrawals near home
                d = at(random.randint(1, 28), 7, 23)
                if ok(d) and d.strftime('%Y-%m-%d') not in self.dormant_dates:
                    self.emit(d, 'atm_withdrawal', 'atm', 'card', 'chip_pin', 'atm',
                              max(10, round(salary * random.uniform(.02, .06) / 10) * 10),   # 2-6% of salary
                              terminal_id=f"ATM_{country}_{random.randint(1, 400):03d}",
                              lat=f"{lat + random.gauss(0, .05):.6f}", lon=f"{lon + random.gauss(0, .05):.6f}")

            month = datetime(month.year + (month.month == 12), month.month % 12 + 1, 1)   # next month

    # [NEW] whole function 
    # Legitimate behaviour that looks like fraud (hard negatives, SRS REQ-ML-017).
    def print_lookalikes(self, start_date, end_date, salary, cat_amt):
        """Legitimate behaviour that looks like fraud (REQ-ML-017), plus account events."""
        country = self.attrs['country']
        devices = self.attrs['devices'].split(';')
        lat, lon = float(self.attrs['lat']), float(self.attrs['long'])
        end = end_date + timedelta(days=1)
        ok = lambda d: start_date <= d < end
        typical = lambda cat: cat_amt[cat]['mean'] * SPEND_SCALE[country] * USD_RATE[country]
        day = lambda s: datetime.strptime(s, '%Y-%m-%d')

        def buy(d, cat, mult, tag, where=None, abroad=None):
            if d.strftime('%Y-%m-%d') in self.dormant_dates:      # card is dormant (smishing victim)
                return
            online = cat.endswith('_net')
            mc = abroad or country
            name = random.choice(merchants[cat]).replace('fraud_', '')
            mid = 'M%08d' % (zlib.crc32(f"{name}|{mc}".encode()) % 10**8)
            la, lo = where or (lat, lon)
            self.emit(d, 'card_purchase', 'online' if online else 'pos', 'card',
                      'ecom' if online else 'contactless', cat, round(typical(cat) * mult, 2),
                      terminal_id=f"{mid}_WEB" if online else f"{mid}_T1",
                      lat='' if online else f"{la + random.uniform(-.25, .25):.6f}",
                      lon='' if online else f"{lo + random.uniform(-.25, .25):.6f}",
                      device_id=devices[0] if online else '', lookalike_type=tag,
                      merchant_id=mid, merchant_name=name, merchant_country=mc)

        # 1) salary-day shopping: half of the months, 1-3 bigger purchases in the 3 days after payday
        m = datetime(start_date.year, start_date.month, 1)
        while m < end:
            if random.random() < .5:
                for _ in range(random.randint(1, 3)):
                    d = m + timedelta(days=PAYDAY[country] - 1, minutes=random.randint(0, 3 * 1440))
                    if ok(d):
                        buy(d, random.choice(['shopping_pos', 'home', 'grocery_pos']), random.uniform(2, 5), 'salary_day')
            m = datetime(m.year + (m.month == 12), m.month % 12 + 1, 1)

        # 2) Eid shopping: last 10 days of Ramadan and the week before Eid al-Adha
        r0, r1 = day(CAL['ramadan'][0]), day(CAL['ramadan'][1])
        for s in (r1 - timedelta(days=10), day(CAL['eid_adha']) - timedelta(days=7)):
            for _ in range(np.random.poisson(2)):
                d = s + timedelta(minutes=random.randint(0, 9 * 1440))
                if ok(d):
                    buy(d, random.choice(['shopping_pos', 'shopping_net', 'kids_pets']), random.uniform(2, 6), 'eid_shopping')

        # 3) Ramadan nights: food and shopping between 21:00 and 02:00
        for _ in range(np.random.poisson(5)):
            d = r0 + timedelta(days=random.randint(0, (r1 - r0).days), hours=21, minutes=random.randint(0, 299))
            if ok(d):
                buy(d, random.choice(['food_dining', 'grocery_pos', 'shopping_pos']), random.uniform(1, 2.5), 'ramadan_night')

        # 4) trip abroad: in-store purchases in the destination country
        if self.trip:
            d0, n, dest = self.trip
            for i in range(n):
                for _ in range(random.randint(1, 4)):
                    d = d0 + timedelta(days=i, hours=random.randint(9, 22), minutes=random.randint(0, 59))
                    if ok(d):
                        buy(d, random.choice(['food_dining', 'shopping_pos', 'misc_pos', 'gas_transport']),
                            random.uniform(1, 3), 'travel', where=ABROAD[dest], abroad=dest)

        # 5) Hajj / Umrah package paid to a licensed agency (JO and SA, 6% of customers)
        if country in ('JO', 'SA') and random.random() < .06:
            d = day(CAL['hajj']) - timedelta(days=random.randint(20, 90)) + timedelta(hours=random.randint(9, 20))
            if ok(d):
                self.emit(d, 'transfer_out', 'instant_transfer', NETWORK[country], 'app', 'transfer',
                          round(random.uniform(2500, 5000) * USD_RATE[country]),
                          payee_id=f"PB_HAJJ_{country}_{random.randint(1, 5)}", payee_country=country,
                          purpose=random.choice(['hajj package', 'umrah package', 'hajj fees']),
                          device_id=devices[0], lookalike_type='hajj_payment')

        # 6) account events (amount 0): new phone, password resets, SIM change
        if self.new_device:
            d = day(self.new_device[0]) + timedelta(hours=random.randint(8, 22), minutes=random.randint(0, 59))
            self.emit(d, 'event_new_device_login', 'app', 'app', '', 'event', 0,
                      device_id=self.new_device[1], lookalike_type='new_phone')
        years = (end_date - start_date).days / 365
        for _ in range(np.random.poisson(0.4 * years)):
            d = start_date + timedelta(minutes=random.randint(0, int((end - start_date).total_seconds() // 60) - 1))
            self.emit(d, 'event_password_reset', 'app', 'app', '', 'event', 0, device_id=devices[0])
        if random.random() < .04 * years:
            d = start_date + timedelta(minutes=random.randint(0, int((end - start_date).total_seconds() // 60) - 1))
            self.emit(d, 'event_sim_change', 'telecom', 'telecom', '', 'event', 0, ip_country='')

    # [NEW] whole function
    # The fraud scenarios from Appendix C of the SRS (REQ-ML-016). They replace most of Sparkov's own
    # one-day fraud burst, which looks the same for every fraud type.
    def print_scenario(self):
        """Write the fraud case chosen in plan_extras (Appendix C of the SRS)."""
        if not self.scenario:
            return
        country = self.attrs['country']
        cid = self.attrs['customer_id']
        devices = self.attrs['devices'].split(';')
        lat, lon = float(self.attrs['lat']), float(self.attrs['long'])
        k = USD_RATE[country] / USD_RATE['JO']                    # amounts below are in JOD -> local currency
        t = self.attack
        step = 1

        def shop(cat, abroad=None):
            name = random.choice(merchants[cat]).replace('fraud_', '')
            mc = abroad or country
            return 'M%08d' % (zlib.crc32(f"{name}|{mc}".encode()) % 10**8), name, mc

        if self.scenario == 'smishing_card_testing':
            sid = f"SMS-{cid}"
            dev = f"DX{cid[1:]}"                                  # the attacker's device, never seen before
            ipc = random.choice([country] + ATTACKER_IP)
            if random.random() < .8:                              # 1-3 tiny test charges
                for _ in range(random.randint(1, 3)):
                    cat = random.choice(['misc_net', 'shopping_net'])
                    mid, name, mc = shop(cat)
                    self.emit(t, 'card_purchase', 'online', 'card', 'ecom', cat, round(random.uniform(.3, 2.0) * k, 2),
                              terminal_id=f"{mid}_WEB", device_id=dev, ip_country=ipc, merchant_id=mid,
                              merchant_name=name, merchant_country=mc,
                              is_fraud=1, fraud_type=self.scenario, scenario_id=sid, scenario_step=step)
                    t += timedelta(minutes=random.uniform(1, 6)); step += 1
            for _ in range(random.randint(2, 6)):                 # large charges at different shops within ~30 min
                t += timedelta(minutes=random.uniform(2, 7))
                cat = random.choice(['shopping_net', 'misc_net', 'travel'])
                mid, name, mc = shop(cat, abroad=random.choice([None, 'US', 'GB']))
                self.emit(t, 'card_purchase', 'online', 'card', 'ecom', cat, round(random.uniform(150, 900) * k, 2),
                          terminal_id=f"{mid}_WEB", device_id=dev, ip_country=ipc, merchant_id=mid,
                          merchant_name=name, merchant_country=mc,
                          is_fraud=1, fraud_type=self.scenario, scenario_id=sid, scenario_step=step)
                step += 1

        elif self.scenario == 'impersonation_otp':
            sid = f"OTP-{cid}"
            # the victim resets the password on their own phone while a fake "bank employee" coaches them
            self.emit(t, 'event_password_reset', 'app', 'app', '', 'event', 0, device_id=devices[0],
                      is_fraud=1, fraud_type=self.scenario, scenario_id=sid, scenario_step=step)
            step += 1
            balance = getattr(self, 'salary', 1000 * k) * random.uniform(.8, 2.0)   # rough balance (real one in Part 5)
            total = balance * random.uniform(.6, .95)
            n = random.randint(2, 5)
            parts = np.random.dirichlet(np.ones(n) * 3) * total
            mule = f"PM{random.randint(0, 29):04d}"               # mule accounts receive from several victims
            t += timedelta(minutes=random.uniform(3, 40))
            for amount in parts:
                self.emit(t, 'transfer_out', 'instant_transfer', NETWORK[country], 'app', 'transfer', round(amount),
                          payee_id=mule, payee_country=country,
                          purpose=random.choice(['family', 'refund', 'investment', 'loan', 'gift']),
                          device_id=devices[0],                    # the victim's own device: identity checks pass
                          is_fraud=1, fraud_type=self.scenario, scenario_id=sid, scenario_step=step)
                t += timedelta(minutes=random.uniform(2, 15)); step += 1

        elif self.scenario == 'sequential_stolen_card':
            sid = f"SEQ-{cid}"
            near = lambda km: (f"{lat + random.gauss(0, km / 111):.6f}", f"{lon + random.gauss(0, km / 111):.6f}")
            mid, name, mc = shop('gas_transport')                  # 1) fuel station near home
            la, lo = near(5)
            self.emit(t, 'card_purchase', 'pos', 'card', 'contactless', 'gas_transport', round(random.uniform(15, 40) * k, 2),
                      terminal_id=f"{mid}_T1", lat=la, lon=lo, merchant_id=mid, merchant_name=name, merchant_country=mc,
                      is_fraud=1, fraud_type=self.scenario, scenario_id=sid, scenario_step=step)
            step += 1
            for _ in range(1 + (random.random() < .5)):            # 2) one or two ATMs
                t += timedelta(minutes=random.uniform(10, 40))
                la, lo = near(10)
                self.emit(t, 'atm_withdrawal', 'atm', 'card', 'chip_pin', 'atm', random.choice([200, 300, 400, 500]) * k,
                          terminal_id=f"ATM_{country}_{random.randint(400, 999):03d}", lat=la, lon=lo,
                          is_fraud=1, fraud_type=self.scenario, scenario_id=sid, scenario_step=step)
                step += 1
            t += timedelta(minutes=random.uniform(30, 120))         # 3) large in-store purchase
            mid, name, mc = shop('shopping_pos')
            la, lo = near(20)
            self.emit(t, 'card_purchase', 'pos', 'card', 'chip', 'shopping_pos', round(random.uniform(400, 1500) * k, 2),
                      terminal_id=f"{mid}_T2", lat=la, lon=lo, merchant_id=mid, merchant_name=name, merchant_country=mc,
                      is_fraud=1, fraud_type=self.scenario, scenario_id=sid, scenario_step=step)

    # (original Sparkov function, unchanged)
    def parse_customer(self, line):
        # separate into a list of attrs
        cols = [c for c in line.strip().split('|')]
        # create a dict of name: value for each column
        return dict(zip(headers, cols))

def valid_date(s):
    try:
        return datetime.strptime(s, "%m-%d-%Y")
    except ValueError:
        msg = "not a valid date: {0!r}".format(s)
        raise argparse.ArgumentTypeError(msg)


def main(customer_file, profile_file, start_date, end_date, out_path=None, start_offset=0, end_offset=sys.maxsize):

    profile_name = profile_file.name
    # [NEW] seed every random generator, so the same command always gives the same data
    # (the original was not reproducible)
    seed = 42 + start_offset * 31 + sum(map(ord, profile_name))
    random.seed(seed); np.random.seed(seed); Faker.seed(seed)
    profile_file_fraud = pathlib.Path(*list(profile_file.parts)[:-1] + [f"fraud_{profile_name}"])

    # setup output to file by redirecting stdout
    original_sys_stdout = sys.stdout
    if out_path is not None:
        f_out = open(out_path, 'w')
        sys.stdout = f_out

    with open(profile_file, 'r') as f:
        profile_obj = json.load(f)
    with open(profile_file_fraud, 'r') as f:
        profile_fraud_obj = json.load(f)

    profile = Profile({**profile_obj})
    profile.set_date_range(start_date, end_date)
    # [NEW] expected monthly card spending (USD) for this profile -> used to set a realistic salary
    tpd = (profile_obj['avg_transactions_per_day']['min'] + profile_obj['avg_transactions_per_day']['max']) / 2
    wts, amts = profile_obj['categories_wt'], profile_obj['categories_amt']
    mean_amt = sum(wts[c] * amts[c]['mean'] for c in wts) / sum(wts.values())
    monthly_spend_usd = tpd * 30 * mean_amt
    fraud_profile = Profile({**profile_fraud_obj})

    inter_val = (end_date - start_date).days - 7
    # for each customer, if the customer fits this profile
    # generate appropriate number of transactions
    with open(customer_file, 'r') as f:
        f.readline()
        print("|".join(headers + transaction_headers))
        line_num = 0
        fail = False
        # skip lines out of range
        while line_num < start_offset:
            try:
                f.readline()
                line_num += 1
            except EOFError:
                # end of file?
                fail = True
                break
        if not fail:
            for row in f.readlines():
                cust = Customer(row)
                if cust.attrs['profile'] == profile_name:
                    cust.plan_extras(start_date, end_date)          # [NEW] decide trip / phone / fraud first
                    is_fraud = 0
                    fraud_flag = random.randint(0,100) # set fraud flag here, as we either gen real or fraud, not both for
                                            # the same day.
                    fraud_dates = []
                    # decide if we generate fraud or not
                    # [CHANGED] was: if fraud_flag < 99:  -> Sparkov gave its fraud burst to 99% of customers.
                    # Now only GENERIC_FRAUD_PCT % of customers, and never someone who has one of our scenarios.
                    if cust.scenario is None and fraud_flag < GENERIC_FRAUD_PCT:
                        fraud_interval = random.randint(1,1) #7->1
                        # rand_interval is the random no of days to be added to start date
                        rand_interval = random.randint(1, inter_val)
                        #random start date is selected
                        newstart = start_date + timedelta(days=rand_interval)
                        # based on the fraud interval , random enddate is selected
                        newend = newstart + timedelta(days=fraud_interval)
                        # we assume that the fraud window can be between 1 to 7 days #7->1
                        fraud_profile.set_date_range(newstart, newend)
                        is_fraud = 1
                        temp_tx_data = fraud_profile.sample_from(is_fraud)
                        fraud_dates = temp_tx_data[3]
                        cust.print_trans(temp_tx_data, is_fraud, fraud_dates)

                    # we're done with fraud (or didn't do it) but still need regular transactions
                    # we pass through our previously selected fraud dates (if any) to filter them
                    # out of regular transactions

                    is_fraud = 0
                    temp_tx_data = profile.sample_from(is_fraud)
                    cust.print_trans(temp_tx_data, is_fraud, fraud_dates)
                    # [NEW] salary (2.6-3.4x the normal spending, in local currency), then the rest of
                    # the customer's year: transfers, look-alikes and the fraud scenario
                    c = cust.attrs['country']
                    salary = round(monthly_spend_usd * SPEND_SCALE[c] * random.uniform(2.6, 3.4) * USD_RATE[c])
                    cust.salary = salary
                    cust.print_account_activity(start_date, end_date, salary)
                    cust.print_lookalikes(start_date, end_date, salary, profile_obj['categories_amt'])
                    cust.print_scenario()
                line_num += 1
                if line_num > end_offset:
                    break

    if out_path is not None:
        sys.stdout = original_sys_stdout
        f_out.close()                       # [NEW] make sure everything is written to the file


if __name__ == '__main__':
    parser = argparse.ArgumentParser('Transaction Generator')
    parser.add_argument('customer_file', type=pathlib.Path, help='Customer file generated with the datagen_customer script')
    parser.add_argument('profile', type=pathlib.Path, help='profile')
    parser.add_argument('start_date', type=valid_date, help='Transactions start date')
    parser.add_argument('end_date', type=valid_date, help='Transactions start date')
    parser.add_argument('-o', '--output', type=pathlib.Path, help='Output file path')

    args = parser.parse_args()

    customer_file = args.customer_file
    profile_file = args.profile
    start_date = args.start_date
    end_date = args.end_date
    out_path = args.output

    main(customer_file, profile_file, start_date, end_date, out_path)
