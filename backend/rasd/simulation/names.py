"""Fictional name pools (Arabic with an English transliteration). Combinations are random and do
not describe real people. Alternate spellings are used only to create identity-matching tests."""

MALE = [
    ("محمد", "Mohammed"), ("أحمد", "Ahmed"), ("سالم", "Salim"), ("سعيد", "Said"), ("خالد", "Khalid"), ("علي", "Ali"),
    ("حمد", "Hamad"), ("ناصر", "Nasser"), ("سيف", "Saif"), ("سلطان", "Sultan"), ("يوسف", "Yousef"), ("عبدالله", "Abdullah"),
    ("عبدالرحمن", "Abdulrahman"), ("فهد", "Fahad"), ("مازن", "Mazin"), ("هيثم", "Haitham"), ("طارق", "Tariq"), ("بدر", "Badr"),
    ("راشد", "Rashid"), ("حمود", "Hamoud"), ("ماجد", "Majid"), ("وليد", "Waleed"), ("زاهر", "Zaher"), ("هلال", "Hilal"),
    ("مسلم", "Muslim"), ("عامر", "Amer"), ("صالح", "Saleh"), ("إبراهيم", "Ibrahim"), ("موسى", "Musa"), ("عيسى", "Issa"),
    ("جمعة", "Juma"), ("مرهون", "Marhoon"), ("حارث", "Harith"), ("قيس", "Qais"), ("أنس", "Anas"), ("ياسر", "Yasser"),
    ("منذر", "Munther"), ("نبهان", "Nabhan"), ("عزان", "Azzan"), ("حمدان", "Hamdan"), ("شهاب", "Shihab"), ("مهند", "Muhannad"),
    ("أيمن", "Ayman"), ("عادل", "Adel"), ("كمال", "Kamal"), ("نزار", "Nizar"), ("رضا", "Ridha"), ("جابر", "Jaber"),
    ("سليمان", "Sulaiman"), ("داود", "Dawood"), ("حسن", "Hassan"), ("حسين", "Hussain"), ("مالك", "Malik"), ("فيصل", "Faisal"),
    ("تركي", "Turki"), ("بسام", "Bassam"), ("غسان", "Ghassan"), ("لؤي", "Luay"), ("مصطفى", "Mustafa"), ("عمر", "Omar"),
    ("عثمان", "Othman"), ("زكريا", "Zakariya"), ("يحيى", "Yahya"), ("ثامر", "Thamer"), ("سامي", "Sami"), ("رائد", "Raed"),
    ("نايف", "Naif"), ("مشعل", "Mishal"), ("عوض", "Awadh"), ("سعود", "Saud"), ("مبارك", "Mubarak"), ("خلفان", "Khalfan"),
    ("حميد", "Humaid"), ("ربيع", "Rabia"), ("شامس", "Shamis"), ("مطر", "Matar"), ("غانم", "Ghanim"), ("جاسم", "Jasim"),
]
FEMALE = [
    ("فاطمة", "Fatma"), ("مريم", "Maryam"), ("عائشة", "Aisha"), ("زينب", "Zainab"), ("خديجة", "Khadija"), ("نورة", "Noora"),
    ("سارة", "Sara"), ("هدى", "Huda"), ("أمل", "Amal"), ("ريم", "Reem"), ("منى", "Muna"), ("سلمى", "Salma"), ("ليلى", "Laila"),
    ("شيخة", "Shaikha"), ("موزة", "Moza"), ("بشرى", "Bushra"), ("رحمة", "Rahma"), ("أسماء", "Asma"), ("هند", "Hind"),
    ("نوال", "Nawal"), ("وفاء", "Wafa"), ("ابتسام", "Ibtisam"), ("عبير", "Abeer"), ("رقية", "Ruqaya"), ("آمنة", "Amna"),
    ("جميلة", "Jamila"), ("حليمة", "Halima"), ("سمية", "Sumaya"), ("لبنى", "Lubna"), ("دانة", "Dana"), ("غادة", "Ghada"),
    ("ميثاء", "Maitha"), ("شذى", "Shatha"), ("نجلاء", "Najla"), ("إيمان", "Iman"), ("حنان", "Hanan"), ("رشا", "Rasha"),
    ("بثينة", "Buthaina"), ("ثريا", "Thuraya"), ("أروى", "Arwa"),
]
FAMILY = [
    ("البلوشي", "Al Balushi"), ("الحارثي", "Al Harthy"), ("الهنائي", "Al Hinai"), ("الرواحي", "Al Rawahi"), ("السيابي", "Al Siyabi"),
    ("اللواتي", "Al Lawati"), ("الكندي", "Al Kindi"), ("المعمري", "Al Mamari"), ("الشكيلي", "Al Shukaili"), ("العامري", "Al Amri"),
    ("البوسعيدي", "Al Busaidi"), ("الغافري", "Al Ghafri"), ("المحروقي", "Al Mahrouqi"), ("الريامي", "Al Riyami"), ("الشحي", "Al Shehhi"),
    ("الفارسي", "Al Farsi"), ("الزدجالي", "Al Zadjali"), ("الحبسي", "Al Habsi"), ("المقبالي", "Al Maqbali"), ("الوهيبي", "Al Wahaibi"),
    ("السعدي", "Al Saadi"), ("الراشدي", "Al Rashdi"), ("الجابري", "Al Jabri"), ("العبري", "Al Abri"), ("الخروصي", "Al Kharusi"),
    ("الشيدي", "Al Shidi"), ("الحسني", "Al Hasani"), ("البطاشي", "Al Battashi"), ("المسكري", "Al Maskari"), ("النعماني", "Al Nomani"),
    ("الصقري", "Al Saqri"), ("الهاشمي", "Al Hashmi"), ("العلوي", "Al Alawi"), ("الإسماعيلي", "Al Ismaili"), ("الضامري", "Al Dhamri"),
    ("الكلباني", "Al Kalbani"), ("الحوسني", "Al Hosni"), ("المنذري", "Al Mundhari"), ("الرحبي", "Al Rahbi"), ("الشبلي", "Al Shibli"),
    ("القاسمي", "Al Qasmi"), ("الغيلاني", "Al Ghailani"), ("التوبي", "Al Toobi"), ("البرواني", "Al Barwani"), ("الفليتي", "Al Fulaiti"),
    ("الجهوري", "Al Jahwari"), ("الربيعي", "Al Rubaie"), ("الطائي", "Al Taie"), ("الهطالي", "Al Hattali"), ("السالمي", "Al Salmi"),
    ("الخنجري", "Al Khanjari"), ("الصوافي", "Al Sawafi"), ("العزري", "Al Azri"), ("المشايخي", "Al Mashaikhi"), ("الحجري", "Al Hajri"),
    ("البادي", "Al Badi"), ("الشماخي", "Al Shamakhi"), ("الوشاحي", "Al Washahi"), ("القصابي", "Al Qassabi"), ("الدرعي", "Al Darai"),
]
# Alternate transliterations used for "similar name / same person?" identity tests.
ALT_SPELLING = {
    "Mohammed": "Muhammad", "Ahmed": "Ahmad", "Salim": "Salem", "Said": "Saeed", "Khalid": "Khaled", "Yousef": "Yusuf",
    "Abdullah": "Abd Allah", "Nasser": "Naser", "Tariq": "Tareq", "Rashid": "Rashed", "Majid": "Majed", "Saleh": "Salih",
    "Hassan": "Hasan", "Hussain": "Hussein", "Fatma": "Fatima", "Aisha": "Ayesha", "Noora": "Nura", "Maryam": "Mariam",
    "Al Harthy": "Al-Harthi", "Al Hinai": "Al-Hinaai", "Al Balushi": "Al-Baloushi", "Al Siyabi": "Al-Seyabi",
    "Al Rawahi": "Al-Rawahy", "Al Lawati": "Al-Lawatiya",
}
BUSINESS_WORDS = [
    ("الحديثة", "Modern"), ("المتحدة", "United"), ("الذهبية", "Golden"), ("الوطنية", "National"), ("الخليجية", "Gulf"),
    ("الشرقية", "Eastern"), ("الساحلية", "Coastal"), ("المتقدمة", "Advanced"), ("الأولى", "First"), ("الدولية", "International"),
    ("الرائدة", "Leading"), ("الزرقاء", "Blue"), ("الخضراء", "Green"), ("الجبلية", "Mountain"), ("الواحة", "Oasis"),
    ("النجمة", "Star"), ("اللؤلؤة", "Pearl"), ("القمة", "Summit"), ("الصخرة", "Rock"), ("الفجر", "Dawn"),
]
BUSINESS_TYPES = [("للتجارة", "Trading"), ("للمقاولات", "Contracting"), ("للخدمات", "Services"), ("للاستيراد والتصدير", "Import Export"),
                  ("للأغذية", "Foods"), ("للسياحة", "Tourism"), ("للتقنية", "Technology"), ("للزراعة", "Agriculture"),
                  ("للنقل", "Logistics"), ("للمعدات", "Equipment")]
