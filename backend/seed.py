"""Demo data, ported from the original prototype's hard-coded JS arrays.

Every seeded account uses the password GIKI@2024, except the admin
(admin@giki.edu.pk / Admin@2024 unless GIKI_ADMIN_EMAIL / GIKI_ADMIN_PASSWORD say otherwise).
With GIKI_SEED_DEMO=false only the admin account is created (seed_admin_only).
"""
import json
import datetime as dt
from datetime import datetime, timedelta, timezone

from werkzeug.security import generate_password_hash

from .config import DEFAULT_CATEGORIES
from .utils import iso, pk_date, utcnow

DEMO_PASSWORD = "GIKI@2024"
ADMIN_PASSWORD = "Admin@2024"
ADMIN_EMAIL = "admin@giki.edu.pk"
ADMIN_NAME = "Marketplace Admin"
# Gets the moderator role only while the admin password is the public demo one too: with a
# private admin password, a moderator account anyone can open would defeat the purpose.
DEMO_MODERATOR = "yousaf.rehman@giki.edu.pk"

TEAM = [
    ("asaad.arfan@giki.edu.pk", "Asaad Arfan", "CS", 3),
    ("ajwa.aamir@giki.edu.pk", "Ajwa Aamir", "CS", 2),
    ("asfar.javed@giki.edu.pk", "Asfar Javed", "CS", 3),
    ("yousaf.rehman@giki.edu.pk", "Yousaf Rehman", "CS", 4),
]

# (email, name, dept, year) for the sellers of the 12 original listings.
SELLERS = [
    ("usman.tariq@giki.edu.pk", "Usman Tariq", "CS", 3),
    ("ali.rehman@giki.edu.pk", "Ali Rehman", "EE", 2),
    ("saad.khan@giki.edu.pk", "Saad Khan", "ME", 4),
    ("bilal.ali@giki.edu.pk", "Bilal Ali", "CE", 3),
    ("hamza.iqbal@giki.edu.pk", "Hamza Iqbal", "CS", 2),
    ("fahad.siddiqui@giki.edu.pk", "Fahad Siddiqui", "EE", 3),
    ("zainab.bibi@giki.edu.pk", "Zainab Bibi", "MGS", 1),
    ("mustafa.qureshi@giki.edu.pk", "Mustafa Qureshi", "ME", 2),
    ("nabeel.ahmed@giki.edu.pk", "Nabeel Ahmed", "CS", 4),
    ("rizwan.shah@giki.edu.pk", "Rizwan Shah", "Math", 3),
    ("ahmed.butt@giki.edu.pk", "Ahmed Butt", "CS", 4),
    ("sana.malik@giki.edu.pk", "Sana Malik", "CHE", 2),
]

DEMO_EMAILS = [email for email, *_ in TEAM + SELLERS]

# seller index, title, price, category, condition, spots, icon, image, sold, age_days, views, description
LISTINGS = [
    (0, "Calculus: Early Transcendentals 8th Ed", 800, "Textbooks", "Good", ["Library Entrance", "Academic Block"],
     "📚", "Calculus_textbook.jpeg", False, 2, 34,
     "Stewart's Calculus, 8th edition. All pages intact, light pencil notes in the first two chapters. "
     "Selling because I've finished MT-101. Price slightly negotiable for serious buyers."),
    (1, "Scientific Calculator FX-991", 2500, "Electronics", "Like New", ["Hostel C", "Cafe"],
     "🔢", "calculator.jpeg", False, 3, 52,
     "Casio FX-991ES Plus, used for one semester only. All buttons work perfectly, comes with the original cover."),
    (2, "Study Desk Lamp (LED)", 1200, "Furniture", "Good", ["Hostel H7", "TUC"],
     "💡", "Study_lamp.jpeg", False, 4, 21,
     "Adjustable LED desk lamp with three brightness levels. Minor scratch on the base, otherwise works like new."),
    (3, "Engineering Physics Textbook", 600, "Textbooks", "Fair", ["Library Entrance"],
     "📖", "Physics_textbook.jpeg", False, 5, 18,
     "Halliday & Resnick. Some underlining throughout but every page is readable. Great for PH-101/102."),
    (4, "USB-C Laptop Charger 65W", 1800, "Electronics", "Good", ["Academic Block", "Cafe"],
     "🔌", "cable.jpeg", True, 6, 40,
     "Genuine 65W USB-C charger. Works with most USB-C laptops and phones. Cable has a slight bend near the plug."),
    (5, "Arduino Uno + Starter Kit", 3500, "Lab Components", "Like New", ["Lab Block"],
     "🤖", "arduino.jpeg", False, 1, 27,
     "Genuine Arduino Uno with breadboard, jumper wires, LEDs, resistors and sensors. Perfect for semester projects."),
    (6, "Hostel Kettle 1.8L", 900, "Furniture", "Good", ["Hostel H9", "Cafe"],
     "☕", "kettle.jpeg", False, 7, 15,
     "1.8L electric kettle, boils fast, no leaks. Small stain on the outside that doesn't affect use."),
    (7, "Basketball Official Size", 700, "Sports", "Fair", ["Sports Ground"],
     "🏀", "basketball.jpeg", False, 8, 12,
     "Size 7 outdoor basketball. Holds air well, normal scuff marks from outdoor play."),
    (8, "Wireless Mouse Logitech M170", 1500, "Electronics", "Like New", ["Academic Block"],
     "🖱️", "mouse.jpeg", False, 2, 44,
     "Logitech M170 wireless mouse with USB receiver. Battery included. Smooth tracking, no issues."),
    (9, "Linear Algebra Textbook", 500, "Textbooks", "Used", ["Library Entrance"],
     "📐", "linearAlgebraTextbook.jpeg", False, 9, 16,
     "Linear Algebra and Its Applications. Dog-eared pages and margin notes from the previous owner (actually useful)."),
    (10, "Mechanical Keyboard TKL", 5500, "Electronics", "Good", ["Hostel H12", "TUC"],
     "⌨️", "mechanical_keyboard.jpeg", False, 1, 63,
     "Tenkeyless mechanical keyboard with red switches — quiet and linear. Comes with the original box and cable."),
    (11, "Lab Coat Medium", 350, "Clothing", "Good", ["Lab Block"],
     "🥼", "labCoat.jpeg", False, 10, 9,
     "Medium-size white lab coat, washed and ironed. All buttons intact. Ready for chemistry labs."),
]

# Reviews from the original reviews-data.js, keyed by listing index (0-based).
# (reviewer, dept, stars, satisfaction, comment, "Mon D")
LISTING_REVIEWS = {
    0: [("Zaid Malik", "CS·Y1", 5, "Excellent", "Perfect condition — all pages clean, no missing chapters. Seller was punctual at the library.", "Apr 25"),
        ("Fatima Raza", "EE·Y2", 5, "Excellent", "Exactly as described. Great price, no haggling needed.", "Apr 18"),
        ("Omar Farooq", "CE·Y2", 4, "Good", "Some highlighting in early chapters but pages are intact. Fair value.", "Apr 10"),
        ("Hina Awan", "CS·Y1", 5, "Excellent", "Quick and smooth transaction at the library entrance. Very professional seller.", "Mar 28"),
        ("Bilal Mir", "CE·Y3", 4, "Good", "Minor spine wear but content is complete. Happy with the purchase.", "Mar 15"),
        ("Sara Qazi", "CS·Y2", 5, "Excellent", "Responded within minutes. Book was clean and well-kept.", "Mar 5"),
        ("Asif Khan", "ME·Y1", 5, "Excellent", "Best textbook deal I found on campus. Seller is reliable.", "Feb 22")],
    1: [("Layla Hassan", "CS·Y1", 5, "Excellent", "Works perfectly, came with original case. Seller demonstrated all functions before selling.", "Apr 27"),
        ("Raza Javed", "EE·Y1", 5, "Excellent", "Mint condition. Exactly what I needed before my circuits exam.", "Apr 21"),
        ("Mariam Tariq", "ME·Y2", 5, "Excellent", "All functions work flawlessly. Very responsive seller.", "Apr 15"),
        ("Talha Ahmed", "CE·Y1", 4, "Good", "Light scratches on the back but fully functional. Happy with the deal.", "Apr 8"),
        ("Zara Iqbal", "CS·Y2", 5, "Excellent", "Couldn't find it new on campus. This saved my semester.", "Apr 1"),
        ("Hamza Butt", "EE·Y2", 5, "Excellent", "All keys working, quick meetup near Hostel C. Would recommend.", "Mar 20"),
        ("Nida Shah", "Math·Y2", 5, "Excellent", "Seller replied in minutes and the meetup was fast.", "Mar 10"),
        ("Faisal Noor", "CE·Y2", 5, "Excellent", "Brought it to the hostel — very convenient. Great seller.", "Feb 28"),
        ("Aisha Siddiqui", "EE·Y1", 4, "Good", "Works well for all my coursework. Good value.", "Feb 15")],
    2: [("Waleed Farhan", "EE·Y1", 5, "Excellent", "Bright, adjustable brightness, great for late-night studying. Seller packed it safely.", "Apr 22"),
        ("Kiran Mehmood", "CS·Y2", 4, "Good", "Works well, minor scratch on base. Does the job perfectly.", "Apr 14"),
        ("Adil Chaudhry", "ME·Y3", 5, "Excellent", "Perfect for exam season. Easy to coordinate with the seller.", "Apr 6"),
        ("Maham Yousuf", "CE·Y1", 4, "Good", "Good condition. USB charging cable was included — nice bonus.", "Mar 25"),
        ("Daniyal Sheikh", "CS·Y3", 5, "Excellent", "Looks almost brand new. Very satisfied with the purchase.", "Mar 12"),
        ("Alia Pervaiz", "EE·Y2", 4, "Good", "Works perfectly. Seller was polite and prompt.", "Feb 28")],
    3: [("Usman Riaz", "CE·Y1", 5, "Excellent", "Textbook was in better condition than described. Great deal!", "Apr 20"),
        ("Samra Zafar", "ME·Y1", 4, "Good", "Some underlines throughout but all readable. Reasonable price.", "Apr 9"),
        ("Imran Bajwa", "CE·Y2", 4, "Good", "Fair condition as described. Seller was upfront about the wear.", "Apr 1"),
        ("Rabia Khalil", "ME·Y2", 3, "Fair", "More worn than photos suggested but still usable for coursework.", "Mar 20"),
        ("Shahzeb Noon", "CE·Y1", 5, "Excellent", "Got exactly what I needed at half the bookshop price.", "Mar 5")],
    4: [("Areeba Karim", "CS·Y1", 5, "Excellent", "Charges at full speed, exactly as advertised. Seller was prompt.", "Apr 24"),
        ("Junaid Rao", "EE·Y3", 5, "Excellent", "Tested before buying — works perfectly with my laptop.", "Apr 16"),
        ("Saima Gul", "CS·Y2", 5, "Excellent", "Saved me from buying a new one. Genuine charger, proper wattage.", "Apr 9"),
        ("Nabeel Mirza", "SE·Y2", 4, "Good", "Cable has slight bend near connector but charges fine.", "Apr 1"),
        ("Tooba Waqar", "CS·Y3", 5, "Excellent", "Quick delivery to hostel. Charger works like new.", "Mar 22"),
        ("Azaan Syed", "EE·Y1", 5, "Excellent", "Compatible with my laptop and phone. Fast and reliable seller.", "Mar 12"),
        ("Sobia Iftikhar", "CS·Y4", 5, "Excellent", "Works with MacBook and Android. Really happy with it.", "Mar 2"),
        ("Hassan Zubair", "ME·Y2", 4, "Good", "Works well, good price. Would recommend.", "Feb 20")],
    5: [("Ammar Qureshi", "EE·Y2", 5, "Excellent", "Complete kit, all components tested and present. Great for learning.", "Apr 26"),
        ("Rohail Ahmed", "CS·Y3", 4, "Good", "Most components work fine. One LED was dead but easily replaced.", "Apr 17"),
        ("Zainab Naseer", "EE·Y1", 5, "Excellent", "Perfect for my semester project. Seller was super helpful.", "Apr 10"),
        ("Talha Sheikh", "CS·Y2", 5, "Excellent", "Came with breadboard and all jumper wires. Really complete set.", "Apr 3"),
        ("Maryam Lodhi", "EE·Y2", 4, "Good", "Arduino board works great. A few minor components missing but not critical.", "Mar 22"),
        ("Fawad Nadeem", "CE·Y3", 5, "Excellent", "Genuine Arduino, not a clone. All sensors work perfectly.", "Mar 11"),
        ("Khadeeja Haq", "EE·Y3", 4, "Good", "Good condition overall. Seller helped me verify everything.", "Feb 28")],
    6: [("Aiman Baig", "MGS·Y2", 5, "Excellent", "Heats up quickly, no leaks, clean interior. Perfect for hostel life.", "Apr 23"),
        ("Basim Tariq", "ME·Y1", 4, "Good", "Works fine. Small stain on the outside but nothing that affects use.", "Apr 11"),
        ("Sidra Hamid", "CS·Y2", 4, "Good", "Good deal for the price. Seller was friendly and on time.", "Mar 29"),
        ("Jawad Amin", "CE·Y1", 4, "Good", "Does the job. Boils fast and easy to carry around.", "Mar 15")],
    7: [("Shahbaz Gill", "ME·Y1", 4, "Good", "Good grip, normal wear for outdoor use. Decent deal.", "Apr 19"),
        ("Iqra Naeem", "CS·Y3", 4, "Good", "Fair condition as described. Holds air well and bounces properly.", "Apr 8"),
        ("Noman Akram", "ME·Y2", 4, "Good", "Used it for a few weeks, still holds air. Easy transaction.", "Mar 27"),
        ("Palwasha Khan", "SE·Y1", 4, "Good", "What you'd expect at this price. Seller was easy to meet.", "Mar 13"),
        ("Yasir Saleem", "ME·Y3", 4, "Good", "Decent ball, some scuff marks but nothing that affects play.", "Feb 25")],
    8: [("Rameen Cheema", "CS·Y1", 5, "Excellent", "Works perfectly, battery included. Seller responded immediately.", "Apr 28"),
        ("Ahad Rauf", "EE·Y2", 5, "Excellent", "Smooth scroll, responsive click. Looks almost new.", "Apr 21"),
        ("Hira Bhatti", "CS·Y2", 5, "Excellent", "Plug and play, no issues at all. Very satisfied.", "Apr 14"),
        ("Saad Babar", "SE·Y2", 4, "Good", "Minor rubber wear on side grips but performance is perfect.", "Apr 7"),
        ("Esha Farid", "CS·Y3", 5, "Excellent", "Exactly what I needed. Seller met me at the academic block on time.", "Apr 1"),
        ("Asad Mehmood", "EE·Y3", 5, "Excellent", "Logitech quality at a great price. Fast and honest seller.", "Mar 22"),
        ("Natasha Zahid", "CS·Y4", 5, "Excellent", "I've bought from this seller before. Always reliable.", "Mar 12"),
        ("Omer Gillani", "ME·Y2", 5, "Excellent", "No lag, smooth movement. Great for programming work.", "Mar 3"),
        ("Bushra Qamar", "EE·Y1", 4, "Good", "Works great. Slightly dusty when received but cleaned easily.", "Feb 20"),
        ("Faizan Ali", "CS·Y2", 5, "Excellent", "Couldn't find it at this price anywhere. Very credible seller.", "Feb 10")],
    9: [("Zara Hussain", "Math·Y2", 4, "Good", "Useful textbook. Some pages dog-eared but readable throughout.", "Apr 20"),
        ("Ahmad Chaudhry", "CS·Y2", 4, "Good", "Good condition for the price. Got what I needed for the semester.", "Apr 12"),
        ("Rukhsar Butt", "Math·Y1", 4, "Good", "Fair deal. Seller was upfront about the condition.", "Apr 4"),
        ("Hamid Paracha", "EE·Y3", 4, "Good", "Pages are clean, just some underlining in margins. Works for studying.", "Mar 25"),
        ("Neelam Akhtar", "Math·Y2", 3, "Fair", "More worn than I expected from the listing description.", "Mar 14"),
        ("Umar Hayat", "CS·Y3", 4, "Good", "Good starter book for the subject. Seller responded quickly.", "Mar 5"),
        ("Iqbal Satti", "Math·Y3", 4, "Good", "Decent condition. Notes in margins from previous owner — actually helpful.", "Feb 22"),
        ("Amina Cheema", "CE·Y2", 3, "Fair", "Usable but showing its age. Price was fair enough.", "Feb 10")],
    10: [("Shoaib Pasha", "CS·Y3", 5, "Excellent", "Clicky keys, perfect for long coding sessions. Came with the original box.", "Apr 29"),
         ("Mahwish Azhar", "SE·Y2", 5, "Excellent", "Superb condition, all keys work. Seller tested it with me on the spot.", "Apr 22"),
         ("Furqan Latif", "CS·Y4", 5, "Excellent", "Proper mechanical feel. Great for long study sessions.", "Apr 14"),
         ("Noor Anwar", "EE·Y3", 5, "Excellent", "No stuck keys, no dead keys. Really satisfied with this seller.", "Apr 7"),
         ("Bilal Shahzad", "CS·Y2", 4, "Good", "Minor keycap shine on common letters but switches are solid.", "Mar 28"),
         ("Zoya Riaz", "SE·Y3", 5, "Excellent", "Great deal for a mechanical keyboard at this price.", "Mar 18"),
         ("Saqlain Qureshi", "CS·Y3", 4, "Good", "Works perfectly. USB cable was included.", "Mar 7"),
         ("Pari Mughal", "EE·Y2", 5, "Excellent", "Best marketplace purchase I've made. Keyboard feels like new.", "Feb 25")],
    11: [("Huzaifa Baig", "CHE·Y1", 5, "Excellent", "Perfect fit, clean and pressed. Ready to use on day one.", "Apr 26"),
         ("Sumayya Rana", "CHE·Y2", 4, "Good", "Good condition, very minor yellowing at collar but not visible.", "Apr 17"),
         ("Muneeb Siddiqui", "BIO·Y1", 5, "Excellent", "Saved me from buying a new one. Very clean and professional.", "Apr 9"),
         ("Amreen Riaz", "CHE·Y3", 4, "Good", "Fits well, all buttons intact. Good deal for the price.", "Mar 28"),
         ("Fahad Durrani", "CHE·Y1", 5, "Excellent", "Arrived washed and ironed. Seller was very considerate.", "Mar 17"),
         ("Tanveer Bibi", "CHE·Y2", 4, "Good", "Works fine for lab use. Seller was accommodating with meetup time.", "Mar 5")],
}

# Reviews the team accounts had received in the original profile page.
TEAM_REVIEWS = {
    "asaad.arfan@giki.edu.pk": [
        ("Ayesha N.", "EE·Y1", 5, "Very honest seller. Item exactly as described. Would buy from again.", "Apr 28"),
        ("M. Hassan", "ME·Y2", 5, "Quick response, smooth meetup, great item.", "Apr 20"),
        ("S. Fatima", "CS·Y3", 4, "Good experience. Item was slightly different from photo but still good value.", "Mar 15")],
    "ajwa.aamir@giki.edu.pk": [
        ("Omar K.", "CS·Y2", 5, "Great seller, item was exactly as described. Quick meetup!", "May 2"),
        ("Zara M.", "EE·Y3", 4, "Smooth transaction. Highly recommend.", "Apr 18")],
    "asfar.javed@giki.edu.pk": [
        ("Ali R.", "ME·Y1", 5, "Perfect condition, exactly as listed. Very responsive.", "Apr 30"),
        ("Hina T.", "CS·Y1", 5, "Super fast response and easy meetup. Will buy again.", "Apr 10"),
        ("Kamran B.", "EE·Y1", 4, "Good seller, item works perfectly.", "Mar 22")],
    "yousaf.rehman@giki.edu.pk": [
        ("Sara J.", "CS·Y3", 5, "Item was in great condition and seller was very helpful.", "May 1")],
}

# (buyer email, listing index, [(from_buyer, text, minutes_ago)], buyer_has_read_all)
CONVERSATIONS = [
    ("asaad.arfan@giki.edu.pk", 0, [
        (True, "Hi, is the calculus book still available?", 70),
        (False, "Yes it is — good condition, all pages intact.", 66),
        (True, "Can you do Rs. 700?", 60),
        (False, "I can do Rs. 750, that's my final price.", 10),
    ], False),
    ("asaad.arfan@giki.edu.pk", 1, [
        (True, "Is the calculator in good shape?", 300),
        (False, "All buttons working fine, used it one semester only.", 295),
        (True, "Meet at Library Entrance tomorrow at 10 AM?", 290),
        (False, "Sure, see you there!", 288),
    ], True),
    ("ajwa.aamir@giki.edu.pk", 10, [
        (True, "What switch type is the keyboard?", 1500),
        (False, "Red switches — quiet and linear, great for typing.", 1490),
    ], True),
]


def _review_date(label):
    """'Apr 25' -> the most recent such date that is not in the future."""
    now = utcnow()
    month_day = datetime.strptime(f"{label} 2000", "%b %d %Y")  # 2000 is a leap year
    dt = datetime(now.year, month_day.month, month_day.day, 12, 0, tzinfo=timezone.utc)
    if dt > now:
        dt = dt.replace(year=now.year - 1)
    return iso(dt)


def demo_logins(conn, admin_email=ADMIN_EMAIL, custom_admin_password=False):
    """The sign-in page's "Test Accounts" buttons. Moderator and admin are left out when the
    admin password was set privately (GIKI_ADMIN_PASSWORD)."""
    rows = [(email, DEMO_PASSWORD) for email in DEMO_EMAILS[:2]]
    if not custom_admin_password:
        rows += [(DEMO_MODERATOR, DEMO_PASSWORD), (admin_email, ADMIN_PASSWORD)]
    out = []
    for email, password in rows:
        user = conn.execute("SELECT role FROM users WHERE email = ? AND status = 'active'", (email,)).fetchone()
        if user and (email != DEMO_MODERATOR or user["role"] == "moderator"):
            out.append({"email": email, "password": password, "role": user["role"]})
    return out


def seed_admin_only(conn, admin_email, admin_password):
    """Production first start: no demo data, just one admin account."""
    conn.execute(
        "INSERT INTO users (email, name, dept, year, password_hash, role, created_at) VALUES (?,?,?,?,?,?,?)",
        (admin_email, ADMIN_NAME, "CS", 4, generate_password_hash(admin_password), "admin", iso(utcnow())))


def seed(conn, admin_email=ADMIN_EMAIL, admin_password=ADMIN_PASSWORD):
    if admin_email in {email for email, *_ in TEAM + SELLERS}:
        raise RuntimeError(f"GIKI_ADMIN_EMAIL {admin_email} is already a demo account; choose another email.")
    now = utcnow()
    created = iso(now - timedelta(days=30))
    # One hash for all demo accounts keeps seeding fast; real accounts get unique salts.
    demo_hash = generate_password_hash(DEMO_PASSWORD)

    def add_user(email, name, dept, year, role="user", pw_hash=demo_hash):
        cur = conn.execute(
            "INSERT INTO users (email, name, dept, year, password_hash, role, is_demo, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)", (email, name, dept, year, pw_hash, role, role != "admin", created))
        return cur.lastrowid

    ids = {}
    ids[admin_email] = add_user(admin_email, ADMIN_NAME, "CS", 4, role="admin",
                                pw_hash=generate_password_hash(admin_password))
    for email, name, dept, year in TEAM + SELLERS:
        moderator = email == DEMO_MODERATOR and admin_password == ADMIN_PASSWORD
        ids[email] = add_user(email, name, dept, year, role="moderator" if moderator else "user")

    listing_ids = []
    for (seller_idx, title, price, cat, cond, spots, icon, image, sold, age, views, desc) in LISTINGS:
        seller_id = ids[SELLERS[seller_idx][0]]
        created_at = now - timedelta(days=age, hours=seller_idx)
        cur = conn.execute(
            """INSERT INTO listings (seller_id, title, description, price, category, condition, icon, spots, status,
                                     duration_days, views, created_at, updated_at, expires_at, sold_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (seller_id, title, desc, price, cat, cond, icon or dict(DEFAULT_CATEGORIES)[cat], json.dumps(spots),
             "sold" if sold else "active", 30, views, iso(created_at), iso(created_at),
             iso(created_at + timedelta(days=30)), iso(now - timedelta(days=1)) if sold else None))
        listing_ids.append(cur.lastrowid)
        conn.execute("INSERT INTO listing_images (listing_id, url, position) VALUES (?,?,0)",
                     (cur.lastrowid, f"/images/{image}"))

    for idx, reviews in LISTING_REVIEWS.items():
        seller_id = ids[SELLERS[LISTINGS[idx][0]][0]]
        product = LISTINGS[idx][1]
        for name, dept, stars, sat, text, date in reviews:
            when = _review_date(date)
            conn.execute(
                """INSERT INTO reviews (seller_id, reviewer_id, reviewer_name, reviewer_dept, listing_id, product, stars,
                                        satisfaction, comment, created_at, updated_at)
                   VALUES (?,NULL,?,?,?,?,?,?,?,?,?)""",
                (seller_id, name, dept, listing_ids[idx], product, stars, sat, text, when, when))

    for email, reviews in TEAM_REVIEWS.items():
        for name, dept, stars, text, date in reviews:
            when = _review_date(date)
            conn.execute(
                """INSERT INTO reviews (seller_id, reviewer_id, reviewer_name, reviewer_dept, listing_id, product, stars,
                                        satisfaction, comment, created_at, updated_at)
                   VALUES (?,NULL,?,?,NULL,?,?,'',?,?,?)""",
                (ids[email], name, dept, "Marketplace purchase", stars, text, when, when))

    for buyer_email, idx, msgs, read_all in CONVERSATIONS:
        buyer_id = ids[buyer_email]
        seller_id = ids[SELLERS[LISTINGS[idx][0]][0]]
        title, icon = LISTINGS[idx][1], LISTINGS[idx][6]
        first = now - timedelta(minutes=msgs[0][2])
        cur = conn.execute(
            """INSERT INTO conversations (listing_id, listing_title, listing_icon, buyer_id, seller_id, created_at)
               VALUES (?,?,?,?,?,?)""", (listing_ids[idx], title, icon, buyer_id, seller_id, iso(first)))
        conv_id = cur.lastrowid
        last_id = buyer_read = 0
        for from_buyer, text, minutes_ago in msgs:
            at = iso(now - timedelta(minutes=minutes_ago))
            m = conn.execute(
                "INSERT INTO messages (conversation_id, sender_id, kind, body, created_at) VALUES (?,?,'text',?,?)",
                (conv_id, buyer_id if from_buyer else seller_id, text, at))
            last_id = m.lastrowid
            if from_buyer or read_all:
                buyer_read = last_id
        conn.execute(
            "UPDATE conversations SET last_message_at = ?, buyer_last_read = ?, seller_last_read = ? WHERE id = ?",
            (iso(now - timedelta(minutes=msgs[-1][2])), buyer_read, last_id, conv_id))

    # One open report so the admin moderation queue has something in it.
    conn.execute(
        "INSERT INTO reports (listing_id, listing_title, subject_user_id, reporter_id, reason, details, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (listing_ids[7], LISTINGS[7][1], ids[SELLERS[7][0]], ids["ajwa.aamir@giki.edu.pk"], "Inaccurate description",
         "The photo looks like a different ball from the one described.", iso(now - timedelta(hours=5))))

    # A clear-out sale and two wanted posts, so those pages aren't empty.
    today = dt.date.fromisoformat(pk_date())
    cur = conn.execute("INSERT INTO clear_out_sales (seller_id, tag, pickup_start, pickup_end, created_at) "
                       "VALUES (?,?,?,?,?)",
                       (ids["ahmed.butt@giki.edu.pk"], "Graduating, everything must go", today.isoformat(),
                        (today + timedelta(days=14)).isoformat(), iso(now)))
    conn.execute("UPDATE listings SET clear_out_id = ? WHERE id = ?", (cur.lastrowid, listing_ids[10]))
    for email, title, max_price, hours in (("sana.malik@giki.edu.pk", "Organic Chemistry textbook", 1200, 30),
                                           ("hamza.iqbal@giki.edu.pk", "Second-hand bicycle", None, 5)):
        conn.execute("INSERT INTO wanted_posts (user_id, title, max_price, created_at) VALUES (?,?,?,?)",
                     (ids[email], title, max_price, iso(now - timedelta(hours=hours))))
