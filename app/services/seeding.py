import re
from app.extensions import db
from app.models import Location, JobCategory, Skill

# All 28 States + 8 Union Territories of India with representative Districts -> Taluks/Tehsils -> Villages/Cities.
# Expandable via CSV/LGD import without changing code structure.
INDIA_LOCATIONS = {
    "Andhra Pradesh": {
        "code": "AP",
        "districts": {
            "Guntur": {"Guntur Urban": ["Guntur City", "BrodiPet"], "Tenali": ["Tenali Town", "Angalakuduru"]},
            "Visakhapatnam": {"Visakhapatnam Rural": ["Anandapuram", "Bheemunipatnam"], "Gajuwaka": ["Gajuwaka", "Kurmannapalem"]},
            "Chittoor": {"Chittoor": ["Chittoor Town", "Gangadhara Nellore"], "Palamaner": ["Palamaner", "Baireddipalle"]},
            "Kurnool": {"Kurnool": ["Kurnool City", "Kallur"], "Adoni": ["Adoni", "Kosigi"]},
        },
    },
    "Arunachal Pradesh": {
        "code": "AR",
        "districts": {
            "Papum Pare": {"Itanagar": ["Itanagar", "Naharlagun"], "Doimukh": ["Doimukh", "Gumto"]},
            "Tawang": {"Tawang": ["Tawang Town", "Kitpi"], "Lumla": ["Lumla", "Bongkhar"]},
        },
    },
    "Assam": {
        "code": "AS",
        "districts": {
            "Kamrup Metropolitan": {"Dispur": ["Guwahati", "Dispur", "Beltola"], "Sonapur": ["Sonapur", "Khetri"]},
            "Dibrugarh": {"Dibrugarh East": ["Dibrugarh Town", "Chabua"], "Naharkatiya": ["Naharkatiya", "Joypur"]},
            "Nagaon": {"Nagaon": ["Nagaon Town", "Raha"], "Kampur": ["Kampur", "Kathiatoli"]},
        },
    },
    "Bihar": {
        "code": "BR",
        "districts": {
            "Patna": {"Patna Sadar": ["Patna City", "Phulwari Sharif"], "Danapur": ["Danapur", "Maner"]},
            "Gaya": {"Gaya Town": ["Gaya", "Bodh Gaya"], "Sherghati": ["Sherghati", "Dobhi"]},
            "Muzaffarpur": {"Musahri": ["Muzaffarpur", "Bochahan"], "Kanti": ["Kanti", "Motipur"]},
            "Darbhanga": {"Darbhanga Sadar": ["Darbhanga", "Bahadurpur"], "Benipur": ["Benipur", "Alinagar"]},
        },
    },
    "Chhattisgarh": {
        "code": "CG",
        "districts": {
            "Raipur": {"Raipur": ["Raipur City", "Naya Raipur"], "Arang": ["Arang", "Kharora"]},
            "Bilaspur": {"Bilaspur": ["Bilaspur City", "Takhatpur"], "Kota": ["Kota", "Ratanpur"]},
            "Durg": {"Durg": ["Durg", "Bhilai"], "Patan": ["Patan", "Utai"]},
        },
    },
    "Goa": {
        "code": "GA",
        "districts": {
            "North Goa": {"Tiswadi": ["Panaji", "Old Goa"], "Bardez": ["Mapusa", "Calangute"]},
            "South Goa": {"Salcete": ["Margao", "Benaulim"], "Mormugao": ["Vasco da Gama", "Cansaulim"]},
        },
    },
    "Gujarat": {
        "code": "GJ",
        "districts": {
            "Ahmedabad": {"Ahmedabad City": ["Ahmedabad", "Maninagar"], "Sanand": ["Sanand", "Bavla"]},
            "Surat": {"Surat City": ["Surat", "Katargam"], "Bardoli": ["Bardoli", "Kamrej"]},
            "Rajkot": {"Rajkot": ["Rajkot City", "Metoda"], "Gondal": ["Gondal", "Jetpur"]},
            "Vadodara": {"Vadodara": ["Vadodara City", "Waghodia"], "Padra": ["Padra", "Karjan"]},
        },
    },
    "Haryana": {
        "code": "HR",
        "districts": {
            "Gurugram": {"Gurugram": ["Gurugram City", "Manesar"], "Sohna": ["Sohna", "Bhondsi"]},
            "Hisar": {"Hisar": ["Hisar City", "Barwala"], "Hansi": ["Hansi", "Narnaund"]},
            "Karnal": {"Karnal": ["Karnal City", "Gharaunda"], "Assandh": ["Assandh", "Nilokheri"]},
        },
    },
    "Himachal Pradesh": {
        "code": "HP",
        "districts": {
            "Shimla": {"Shimla Urban": ["Shimla", "Sanjauli"], "Theog": ["Theog", "Matiana"]},
            "Kangra": {"Dharamshala": ["Dharamshala", "McLeod Ganj"], "Palampur": ["Palampur", "Baijnath"]},
        },
    },
    "Jharkhand": {
        "code": "JH",
        "districts": {
            "Ranchi": {"Kanke": ["Ranchi City", "Kanke"], "Ormanjhi": ["Ormanjhi", "Angara"]},
            "East Singhbhum": {"Golmuri-cum-Jugsalai": ["Jamshedpur", "Mango"], "Ghatshila": ["Ghatshila", "Musabani"]},
            "Dhanbad": {"Dhanbad": ["Dhanbad City", "Jharia"], "Govindpur": ["Govindpur", "Nirsa"]},
        },
    },
    "Karnataka": {
        "code": "KA",
        "districts": {
            "Bengaluru Urban": {"Bengaluru North": ["Yelahanka", "Hebbal", "Peenya"], "Bengaluru South": ["Bengaluru City", "Kengeri", "Electronic City"], "Anekal": ["Anekal", "Attibele"]},
            "Bengaluru Rural": {"Devanahalli": ["Devanahalli", "Vijayapura"], "Doddaballapura": ["Doddaballapura", "Dabaspet"], "Hoskote": ["Hoskote", "Nandagudi"]},
            "Mandya": {"Mandya": ["Mandya City", "Keragodu", "Dudda"], "Maddur": ["Maddur", "Koppa"], "Malavalli": ["Malavalli", "Halagur"], "Pandavapura": ["Pandavapura", "Melukote"]},
            "Mysuru": {"Mysuru": ["Mysuru City", "Bogadi", "Nanjangud Road"], "Hunsur": ["Hunsur", "Bilikere"], "Nanjangud": ["Nanjangud", "Kalale"]},
            "Dharwad": {"Hubballi": ["Hubballi", "Unkal"], "Dharwad": ["Dharwad City", "Alnavar"]},
            "Belagavi": {"Belagavi": ["Belagavi City", "Kakati"], "Gokak": ["Gokak", "Mudalagi"]},
            "Dakshina Kannada": {"Mangaluru": ["Mangaluru City", "Surathkal"], "Bantwal": ["Bantwal", "BC Road"]},
            "Kalaburagi": {"Kalaburagi": ["Kalaburagi City", "Sedam Road"], "Aland": ["Aland", "Nimburga"]},
            "Shivamogga": {"Shivamogga": ["Shivamogga City", "Bhadravathi"], "Sagara": ["Sagara", "Jog"]},
            "Tumakuru": {"Tumakuru": ["Tumakuru City", "Kyathasandra"], "Sira": ["Sira", "Tiptur"]},
        },
    },
    "Kerala": {
        "code": "KL",
        "districts": {
            "Ernakulam": {"Kanayannur": ["Kochi", "Tripunithura"], "Aluva": ["Aluva", "Angamaly"]},
            "Thiruvananthapuram": {"Thiruvananthapuram": ["Thiruvananthapuram City", "Kazhakootam"], "Neyyattinkara": ["Neyyattinkara", "Balaramapuram"]},
            "Kozhikode": {"Kozhikode": ["Kozhikode City", "Beypore"], "Vadakara": ["Vadakara", "Quilandy"]},
        },
    },
    "Madhya Pradesh": {
        "code": "MP",
        "districts": {
            "Bhopal": {"Huzur": ["Bhopal City", "Kolar"], "Berasia": ["Berasia", "Gunga"]},
            "Indore": {"Indore": ["Indore City", "Rau"], "Mhow": ["Mhow", "Pithampur Road"]},
            "Jabalpur": {"Jabalpur": ["Jabalpur City", "Bhedaghat"], "Sihora": ["Sihora", "Majholi"]},
            "Gwalior": {"Gwalior": ["Gwalior City", "Morar"], "Dabra": ["Dabra", "Bhitarwar"]},
        },
    },
    "Maharashtra": {
        "code": "MH",
        "districts": {
            "Mumbai Suburban": {"Andheri": ["Andheri", "Jogeshwari"], "Kurla": ["Kurla", "Ghatkopar"]},
            "Pune": {"Pune City": ["Pune", "Hinjewadi"], "Baramati": ["Baramati", "Malegaon BK"], "Shirur": ["Shirur", "Ranjangaon"]},
            "Nagpur": {"Nagpur Urban": ["Nagpur City", "Hingna"], "Kamptee": ["Kamptee", "Mauda"]},
            "Nashik": {"Nashik": ["Nashik City", "Satpur"], "Malegaon": ["Malegaon", "Sinnar"]},
            "Kolhapur": {"Karvir": ["Kolhapur", "Shiroli"], "Ichalkaranji": ["Ichalkaranji", "Hatkanangale"]},
        },
    },
    "Manipur": {
        "code": "MN",
        "districts": {
            "Imphal West": {"Lamphelpat": ["Imphal", "Lamphel"], "Wangoi": ["Wangoi", "Mayang Imphal"]},
            "Thoubal": {"Thoubal": ["Thoubal Town", "Yairipok"], "Lilong": ["Lilong", "Khekman"]},
        },
    },
    "Meghalaya": {
        "code": "ML",
        "districts": {
            "East Khasi Hills": {"Mylliem": ["Shillong", "Mawpat"], "Sohra": ["Cherrapunji", "Laitkynsew"]},
            "West Garo Hills": {"Rongram": ["Tura", "Asanang"], "Dalu": ["Dalu", "Barengapara"]},
        },
    },
    "Mizoram": {
        "code": "MZ",
        "districts": {
            "Aizawl": {"Tlangnuam": ["Aizawl", "Seling"], "Thingsulthliah": ["Thingsulthliah", "Saitual"]},
            "Lunglei": {"Lunglei": ["Lunglei Town", "Hnahthial"]},
        },
    },
    "Nagaland": {
        "code": "NL",
        "districts": {
            "Kohima": {"Kohima Sadar": ["Kohima", "Jakhama"], "Chiephobozou": ["Chiephobozou", "Botsa"]},
            "Dimapur": {"Dimapur Sadar": ["Dimapur", "Chumoukedima"]},
        },
    },
    "Odisha": {
        "code": "OD",
        "districts": {
            "Khordha": {"Bhubaneswar": ["Bhubaneswar", "Jatni"], "Khordha": ["Khordha Town", "Tangi"]},
            "Cuttack": {"Cuttack Sadar": ["Cuttack City", "Choudwar"], "Athagarh": ["Athagarh", "Banki"]},
            "Ganjam": {"Berhampur": ["Berhampur", "Gopalpur"], "Chhatrapur": ["Chhatrapur", "Hinjilicut"]},
        },
    },
    "Punjab": {
        "code": "PB",
        "districts": {
            "Ludhiana": {"Ludhiana East": ["Ludhiana City", "Sahnewal"], "Jagraon": ["Jagraon", "Raikot"]},
            "Amritsar": {"Amritsar I": ["Amritsar City", "Verka"], "Ajnala": ["Ajnala", "Ramdass"]},
            "Jalandhar": {"Jalandhar I": ["Jalandhar City", "Kartarpur"], "Phillaur": ["Phillaur", "Nakodar"]},
        },
    },
    "Rajasthan": {
        "code": "RJ",
        "districts": {
            "Jaipur": {"Jaipur": ["Jaipur City", "Sanganer"], "Chomu": ["Chomu", "Shahpura"]},
            "Jodhpur": {"Jodhpur": ["Jodhpur City", "Boranada"], "Bilara": ["Bilara", "Pipar City"]},
            "Udaipur": {"Girwa": ["Udaipur City", "Debari"], "Salumbar": ["Salumbar", "Kherwara"]},
            "Kota": {"Ladpura": ["Kota City", "Kaithoon"], "Ramganj Mandi": ["Ramganj Mandi", "Sangod"]},
        },
    },
    "Sikkim": {
        "code": "SK",
        "districts": {
            "Gangtok": {"Gangtok": ["Gangtok", "Ranipool"], "Pakyong": ["Pakyong", "Rongli"]},
            "Namchi": {"Namchi": ["Namchi Town", "Jorethang"]},
        },
    },
    "Tamil Nadu": {
        "code": "TN",
        "districts": {
            "Chennai": {"Egmore": ["Chennai City", "Guindy"], "Ambattur": ["Ambattur", "Avadi"]},
            "Coimbatore": {"Coimbatore South": ["Coimbatore", "Peelamedu"], "Pollachi": ["Pollachi", "Kinathukadavu"]},
            "Madurai": {"Madurai North": ["Madurai City", "Melur"], "Thirumangalam": ["Thirumangalam", "Usilampatti"]},
            "Salem": {"Salem": ["Salem City", "Omalur"], "Attur": ["Attur", "Mettur"]},
        },
    },
    "Telangana": {
        "code": "TS",
        "districts": {
            "Hyderabad": {"Charminar": ["Hyderabad", "Secunderabad"], "Khairatabad": ["Madhapur", "Kukatpally"]},
            "Warangal": {"Warangal": ["Warangal City", "Kazipet"], "Narsampet": ["Narsampet", "Wardhannapet"]},
            "Nizamabad": {"Nizamabad": ["Nizamabad City", "Bodhan"], "Armoor": ["Armoor", "Balkonda"]},
        },
    },
    "Tripura": {
        "code": "TR",
        "districts": {
            "West Tripura": {"Sadar": ["Agartala", "Jirania"], "Mohanpur": ["Mohanpur", "Hezamara"]},
            "Gomati": {"Udaipur": ["Udaipur Town", "Kakraban"]},
        },
    },
    "Uttar Pradesh": {
        "code": "UP",
        "districts": {
            "Lucknow": {"Lucknow": ["Lucknow City", "Chinhat"], "Malihabad": ["Malihabad", "Mohanlalganj"]},
            "Varanasi": {"Varanasi Sadar": ["Varanasi City", "Ramnagar"], "Pindra": ["Pindra", "Cholapur"]},
            "Kanpur Nagar": {"Kanpur": ["Kanpur City", "Panki"], "Bilhaur": ["Bilhaur", "Ghatampur"]},
            "Agra": {"Agra": ["Agra City", "Etmadpur"], "Fatehabad": ["Fatehabad", "Kheragarh"]},
            "Prayagraj": {"Sadar": ["Prayagraj City", "Naini"], "Phulpur": ["Phulpur", "Soraon"]},
        },
    },
    "Uttarakhand": {
        "code": "UK",
        "districts": {
            "Dehradun": {"Dehradun": ["Dehradun City", "Doiwala"], "Rishikesh": ["Rishikesh", "Vikasnagar"]},
            "Haridwar": {"Haridwar": ["Haridwar City", "SIDCUL"], "Roorkee": ["Roorkee", "Laksar"]},
        },
    },
    "West Bengal": {
        "code": "WB",
        "districts": {
            "Kolkata": {"Kolkata": ["Kolkata City", "Salt Lake", "Behala"]},
            "North 24 Parganas": {"Barasat": ["Barasat", "Madhyamgram"], "Barrackpore": ["Barrackpore", "Khardaha"]},
            "Howrah": {"Howrah Sadar": ["Howrah", "Sankrail"], "Uluberia": ["Uluberia", "Bagnan"]},
            "Bardhaman": {"Purba Bardhaman": ["Bardhaman Town", "Memari"], "Kalna": ["Kalna", "Katwa"]},
        },
    },
    # 8 Union Territories
    "Andaman and Nicobar Islands": {
        "code": "AN",
        "districts": {
            "South Andaman": {"Port Blair": ["Port Blair", "Bambooflat"], "Ferrargunj": ["Ferrargunj", "Wimberlygunj"]},
            "Nicobar": {"Car Nicobar": ["Car Nicobar", "Malacca"]},
        },
    },
    "Chandigarh": {
        "code": "CH",
        "districts": {
            "Chandigarh": {"Chandigarh": ["Chandigarh City", "Manimajra", "Dhanas"]},
        },
    },
    "Dadra and Nagar Haveli and Daman and Diu": {
        "code": "DN",
        "districts": {
            "Dadra and Nagar Haveli": {"Silvassa": ["Silvassa", "Naroli", "Khanvel"]},
            "Daman": {"Daman": ["Nani Daman", "Moti Daman"]},
            "Diu": {"Diu": ["Diu Town", "Ghoghla"]},
        },
    },
    "Delhi": {
        "code": "DL",
        "districts": {
            "Central Delhi": {"Karol Bagh": ["Karol Bagh", "Connaught Place"]},
            "South Delhi": {"Saket": ["Saket", "Hauz Khas", "Mehrauli"]},
            "North West Delhi": {"Rohini": ["Rohini", "Narela", "Bawana"]},
        },
    },
    "Jammu and Kashmir": {
        "code": "JK",
        "districts": {
            "Srinagar": {"Srinagar North": ["Srinagar", "Hazratbal"], "Srinagar South": ["Lal Chowk", "Pantha Chowk"]},
            "Jammu": {"Jammu": ["Jammu City", "Bari Brahmana"], "Akhnoor": ["Akhnoor", "R.S. Pura"]},
        },
    },
    "Ladakh": {
        "code": "LA",
        "districts": {
            "Leh": {"Leh": ["Leh Town", "Choglamsar"], "Nubra": ["Diskit", "Hunder"]},
            "Kargil": {"Kargil": ["Kargil Town", "Sankoo"]},
        },
    },
    "Lakshadweep": {
        "code": "LD",
        "districts": {
            "Lakshadweep": {"Kavaratti": ["Kavaratti", "Agatti", "Minicoy"]},
        },
    },
    "Puducherry": {
        "code": "PY",
        "districts": {
            "Puducherry": {"Puducherry": ["Puducherry City", "Oulgaret", "Villianur"]},
            "Karaikal": {"Karaikal": ["Karaikal Town", "Tirunallar"]},
        },
    },
}

DEFAULT_CATEGORIES = [
    # Daily Wage & Skilled Trades
    ("Agricultural Workers", "agricultural-workers", "Farm work, harvesting, irrigation, and dairy support", "bi-tree", True, 1),
    ("Construction Workers", "construction-workers", "Masonry, centring, tile work, and building helpers", "bi-bricks", True, 2),
    ("Factory Helpers", "factory-helpers", "Production line, packing, sorting, and assembly helpers", "bi-gear-wide-connected", True, 3),
    ("Drivers", "drivers", "Tractor, LMV, truck, auto, and commercial drivers", "bi-truck", True, 4),
    ("Delivery Workers", "delivery-workers", "Local parcel, grocery, milk, and courier delivery", "bi-bicycle", True, 5),
    ("Electricians", "electricians", "House wiring, motor repair, and industrial electrical work", "bi-lightning-charge", True, 6),
    ("Plumbers", "plumbers", "Pipe fitting, borewell, bathroom, and water line maintenance", "bi-wrench-adjustable", True, 7),
    ("Painters", "painters", "Interior, exterior, building, and industrial painting", "bi-paint-bucket", True, 8),
    ("Carpenters", "carpenters", "Furniture making, door fitting, and woodwork", "bi-hammer", True, 9),
    ("Welders & Fabricators", "welders", "Arc/gas welding, gate grill work, and metal fabrication", "bi-fire", True, 10),
    ("Housekeeping & Cleaning", "housekeeping", "Home, office, hospital, and facility housekeeping", "bi-bucket", True, 11),
    ("General Labourers", "general-labourers", "Site helpers, earthwork, warehouse, and general manual work", "bi-person-workspace", True, 12),
    ("Loading & Unloading Workers", "loading-unloading", "Godown, mandi, transport, and cargo loading helpers", "bi-box-seam", True, 13),
    ("Hotel & Kitchen Workers", "hotel-workers", "Cooks, kitchen helpers, waiters, and catering staff", "bi-cup-hot", True, 14),
    # Formal, Semi-Skilled & Professional Categories
    ("Retail & Shop Assistants", "retail-shop", "Salespersons, billing cashiers, and store helpers", "bi-shop", False, 15),
    ("Security & Watchman", "security-watchman", "Day/night security guards, gatekeepers, and supervisors", "bi-shield-check", False, 16),
    ("Machine Operators & ITI", "machine-operators", "CNC, lathe, textile loom, and technical operators", "bi-cpu", False, 17),
    ("Tailoring & Garments", "tailoring-garments", "Sewing machine operators, master tailors, and embroidery", "bi-scissors", False, 18),
    ("Office, Data Entry & Admin", "office-admin", "Clerical, computer operator, reception, and front office", "bi-laptop", False, 19),
    ("Accounting & Finance", "accounting-finance", "Tally, GST billing, store accounts, and microfinance", "bi-calculator", False, 20),
    ("Healthcare & Nursing", "healthcare-nursing", "Nurses, pharmacy assistants, ward boys, and lab helpers", "bi-heart-pulse", False, 21),
    ("Teaching & Training", "teaching-training", "School teachers, tuition tutors, and skill trainers", "bi-book", False, 22),
    ("IT & Technical Support", "it-support", "Software, hardware repair, networking, and field technicians", "bi-pc-display", False, 23),
]

DEFAULT_SKILLS = [
    ("Farming & Harvesting", "Agriculture"),
    ("Tractor Driving", "Agriculture"),
    ("Dairy & Livestock Care", "Agriculture"),
    ("Masonry / Mason", "Construction"),
    ("Bar Bending & Centring", "Construction"),
    ("Tile & Granite Fitting", "Construction"),
    ("House Wiring", "Electrical"),
    ("Motor Winding", "Electrical"),
    ("Plumbing & Pipe Fitting", "Plumbing"),
    ("Carpentry & Woodwork", "Carpentry"),
    ("Arc & Gas Welding", "Welding"),
    ("Building Painting", "Painting"),
    ("Two-Wheeler Driving", "Delivery"),
    ("LMV Driving (Car/Van)", "Drivers"),
    ("HMV / Truck Driving", "Drivers"),
    ("Loading & Unloading", "Warehouse"),
    ("Packing & Sorting", "Factory"),
    ("Machine Operation", "Factory"),
    ("CNC / Lathe Operation", "ITI"),
    ("Tailoring & Stitching", "Garments"),
    ("Cooking & Catering", "Hotel"),
    ("Housekeeping", "Housekeeping"),
    ("Security Guarding", "Security"),
    ("Shop Billing & Sales", "Retail"),
    ("Computer Basics", "Office"),
    ("Data Entry", "Office"),
    ("Tally & GST", "Accounting"),
    ("MS Excel", "Office"),
    ("Customer Service", "Retail"),
    ("First Aid & Patient Care", "Healthcare"),
    ("Teaching & Tutoring", "Education"),
    ("Mobile & Hardware Repair", "Technical"),
    ("Python / Web Development", "IT"),
]


def _slugify(val: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", val.lower()).strip("-")


def _get_or_create_location(name: str, level: str, parent_id: int | None, code: str | None = None) -> Location:
    loc = Location.query.filter_by(name=name, level=level, parent_id=parent_id).first()
    if not loc:
        loc = Location(name=name, level=level, parent_id=parent_id, code=code)
        db.session.add(loc)
        db.session.flush()
    return loc


def seed_locations() -> dict:
    """Seed India -> all 36 States/UTs -> Districts -> Taluks -> Villages/Cities idempotently."""
    india = _get_or_create_location("India", "country", None, code="IN")
    counts = {"states": 0, "districts": 0, "taluks": 0, "villages": 0}

    for state_name, state_data in INDIA_LOCATIONS.items():
        state = _get_or_create_location(
            state_name, "state", india.id, code=state_data.get("code")
        )
        counts["states"] += 1
        for dist_name, taluks in state_data["districts"].items():
            dist = _get_or_create_location(dist_name, "district", state.id)
            counts["districts"] += 1
            for taluk_name, villages in taluks.items():
                taluk = _get_or_create_location(taluk_name, "taluk", dist.id)
                counts["taluks"] += 1
                for village_name in villages:
                    _get_or_create_location(village_name, "village_city", taluk.id)
                    counts["villages"] += 1

    db.session.commit()
    return counts


def seed_categories_and_skills() -> dict:
    """Seed default job categories and skills idempotently."""
    cat_count = 0
    for name, slug, desc, icon, is_dw, order in DEFAULT_CATEGORIES:
        existing = JobCategory.query.filter_by(slug=slug).first()
        if not existing:
            db.session.add(
                JobCategory(
                    name=name,
                    slug=slug,
                    description=desc,
                    icon=icon,
                    is_daily_wage=is_dw,
                    display_order=order,
                )
            )
            cat_count += 1

    skill_count = 0
    for s_name, hint in DEFAULT_SKILLS:
        slug = _slugify(s_name)
        existing = Skill.query.filter_by(slug=slug).first()
        if not existing:
            db.session.add(Skill(name=s_name, slug=slug, category_hint=hint))
            skill_count += 1

    db.session.commit()
    return {"categories_added": cat_count, "skills_added": skill_count}


def seed_all() -> dict:
    loc_stats = seed_locations()
    cat_stats = seed_categories_and_skills()
    return {**loc_stats, **cat_stats}
