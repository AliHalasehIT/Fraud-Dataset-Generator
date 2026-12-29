from faker import Faker
import sys
from datetime import date
import random
from main_config import MainConfig
import argparse
import pathlib
from bisect import bisect_left

#regional settings (simulation parameters)
CURRENCY = {"JO": "JOD", "SA": "SAR", "AE": "AED"}
BIN_POOL = {"JO": ["417821", "428390", "453317", "461020", "470912", "488245"],
            "SA": ["510032", "524411", "539020", "541758", "562200", "587341"],
            "AE": ["408120", "433016", "447755", "459903", "471020", "494418"]}
ISP = {"JO": ["Zain JO", "Orange JO", "Umniah"], "SA": ["STC", "Mobily", "Zain KSA"], "AE": ["e&", "du"]}
EXPAT_SHARE = {"JO": 0.10, "SA": 0.35, "AE": 0.60}
EXPAT_HOME = ["EG", "IN", "PK", "PH", "SY", "LB", "JO", "BD"]

headers = [
    'customer_id', 'account_id', 'card_token', 'card_bin', 'gender',
    'city', 'state', 'zip', 'lat', 'long', 'city_pop',
    'dob', 'country', 'currency', 'isp', 'devices', 'is_expat', 'expat_home',
    'profile'
]


def make_cities():
    cities = {}
    with open('./demographic_data/locations_partitions.csv', 'r') as f:
        for line in f.readlines()[1:]:
            cdf, output = line.strip().split(',')
            cities[float(cdf)] = output.split('|')
        return cities


def make_age_gender_dict():
    gender_age = {}
    prev = 0
    with open('./demographic_data/age_gender_demographics.csv', 'r') as f:
        for line in f.readlines()[1:]:
            l = line.strip().split(',')
            prev += float(l[3])
            gender_age[prev] = (l[2], float(l[1]))
        return gender_age


class Customer:
    'Randomly generates all the attributes for a customer'

    def __init__(self, config, seed_num=None):
        self.fake = Faker()
        if seed_num is not None:
            Faker.seed(seed_num)
        #turn all profiles into dicts to work with
        self.all_profiles = MainConfig(config).config
        self.count = 0                                   #Counter to number customers and accounts

    def generate_customer(self):
        self.gender, self.dob, self.age = self.generate_age_gender()
        self.addy = self.get_random_location()           # [city, state, zip, lat, long, city_pop]
        self.count += 1
        country = self.addy[1][:2]                       # for example "JO-AM" -> "JO"
        is_expat = random.random() < EXPAT_SHARE[country]
        devices = ";".join(f"D{self.count:05d}{j}" for j in range(random.randint(1, 2)))
        return [
            f"C{self.count:05d}",                        # customer_id
            f"A{self.count:06d}",                        # account_id
            "tok_" + self.fake.hexify("^" * 12),         # card_token (instead of a real card number)
            random.choice(BIN_POOL[country]),            # card_bin (first 6 digits of the card)
            self.gender,
        ] + self.addy + [
            self.dob,
            country,
            CURRENCY[country],
            random.choice(ISP[country]),                 # internet provider
            devices,                                     # usual phones/laptops, separated by ';'
            str(int(is_expat)),                          # 1 = expatriate
            random.choice([h for h in EXPAT_HOME if h != country]) if is_expat else "",
            self.find_profile(),
        ]

    def get_first_name(self):
        if self.gender == 'M':
            return self.fake.first_name_male()
        else:
            return self.fake.first_name_female()

    def generate_age_gender(self):
        n = random.random()
        g_a = age_gender[min([a for a in age_gender if a > n])]

        while True:
            age = int(g_a[1])
            today = date.today()
            try:
                rand_date = self.fake.date_time_this_century()
                # find birthyear, which is today's year - age - 1 if today's month,day is smaller than dob month,day
                birth_year = today.year - age - ((today.month, today.day) < (rand_date.month, rand_date.day))
                dob = rand_date.replace(year=birth_year)

                # return first letter of gender, dob and age
                return g_a[0][0], dob.strftime("%Y-%m-%d"), age
            except:
                pass

    # find nearest city
    def get_random_location(self):
        """
        Assumes lst is sorted. Returns closest value to num.
        """
        num = random.random()
        lst = list(cities.keys())
        pos = bisect_left(lst, num)
        if pos == 0:
            return cities[lst[0]]
        if pos == len(cities):
            return cities[lst[-1]]
        before = lst[pos - 1]
        after = lst[pos]
        if after - num < num - before:
            return cities[after]
        else:
            return cities[before]

    def find_profile(self):
        city_pop = float(self.addy[-1])

        match = []
        for pro in self.all_profiles:
            # -1 represents infinity
            if (self.gender in self.all_profiles[pro]['gender']
                and self.age >= self.all_profiles[pro]['age'][0]
                and (self.age < self.all_profiles[pro]['age'][1] 
                    or self.all_profiles[pro]['age'][1] == -1) 
                and city_pop >= self.all_profiles[pro]['city_pop'][0] 
                and (city_pop < self.all_profiles[pro]['city_pop'][1] 
                    or self.all_profiles[pro]['city_pop'][1] == -1)
                ):
                match.append(pro)
        if match == []:
            match.append('leftovers.json')

        # found overlap -- write to log file but continue
        if len(match) > 1:
            with open('profile_overlap_warnings.log', 'a') as f:
                f.write(f"{' '.join(match)}: {self.gender} {str(self.age)} {str(city_pop)}\n")
        return match[0]


def main(num_cust, seed_num, config, out_path):
    if num_cust <= 0 or seed_num is None or config is None:
        parser.print_help()
        exit(1)

    # setup output to file by redirecting stdout
    original_sys_stdout = sys.stdout
    if out_path is not None:
        f_out = open(out_path, 'w')
        sys.stdout = f_out

    # print headers
    print("|".join(headers))
    random.seed(seed_num)
    c = Customer(config=config, seed_num=seed_num)
    for _ in range(num_cust):
        customer_data = c.generate_customer()
        print("|".join(customer_data))


    # restore original sdtout when done
    if out_path is not None:
        sys.stdout = original_sys_stdout


cities = make_cities()
age_gender = make_age_gender_dict()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Customer Generator')
    parser.add_argument('count', type=int, help='Number of customers to generate', default=10)
    parser.add_argument('seed', type=int, nargs='?', help='Random generator seed', default=42)
    parser.add_argument('config', type=pathlib.Path, nargs='?', help='Profile config file (typically profiles/main_config.json")', default='./profiles/main_config.json')
    parser.add_argument('-o', '--output', type=pathlib.Path, help='Output file path', default=None)

    args = parser.parse_args()
    num_cust = args.count
    seed_num = args.seed
    config = args.config
    out_path = args.output

    main(num_cust, seed_num, config, out_path)

