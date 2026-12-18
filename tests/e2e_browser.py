"""End-to-end browser test of the whole app (optional; not run by pytest).

Starts its own server on a throwaway database, drives the real UI in Chrome
through every major flow, and fails on any assertion or JavaScript error.

    pip install playwright        # uses your installed Google Chrome
    python tests/e2e_browser.py   # add --show to watch it run, --shots DIR to keep the screenshots
"""
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.security import generate_password_hash

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 5099
BASE = f"http://127.0.0.1:{PORT}"
HEADLESS = "--show" not in sys.argv
WORK = tempfile.mkdtemp(prefix="giki_e2e_")
OUT = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else os.path.join(WORK, "shots")
os.makedirs(OUT, exist_ok=True)
IMG = os.path.join(WORK, "upload.png")
buf = io.BytesIO()
Image.new("RGB", (900, 600), (40, 120, 200)).save(IMG, "PNG")
GIF = os.path.join(WORK, "animation.gif")
Image.new("RGB", (60, 40), (200, 40, 40)).save(GIF, "GIF")


def start_server():
    env = dict(os.environ, GIKI_DB_PATH=os.path.join(WORK, "e2e.db"), GIKI_UPLOAD_DIR=os.path.join(WORK, "uploads"))
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "run.py"), "--port", str(PORT)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE + "/api/health", timeout=1)
            return proc
        except OSError:
            time.sleep(0.25)
    proc.kill()
    raise SystemExit("server did not start")


errors = []
step_no = [0]


def step(name):
    step_no[0] += 1
    print(f"[{step_no[0]:02d}] {name}", flush=True)


def watch(page, label):
    page.on("pageerror", lambda e: errors.append(f"{label} pageerror: {e}"))

    def on_console(msg):
        if msg.type == "error":
            text = msg.text
            # A 4xx response the UI handles on purpose shows up as a console resource error.
            if "Failed to load resource" in text:
                return
            errors.append(f"{label} console: {text}")
    page.on("console", on_console)


def shot(page, name):
    page.screenshot(path=os.path.join(OUT, name + ".png"), full_page=False)


def toast(page, text):
    expect(page.locator(".tos", has_text=text).last).to_be_visible()


def decide(page, row, decision, note, hide=False):
    """Decide a report in the moderation dialog."""
    row.locator("[data-decide]").click()
    page.check(f"#dec-{decision}")
    if hide:
        page.check("#dec-hide")
    page.fill("#dec-note", note)
    page.click("#dec-submit")


def login(page, email, password="GIKI@2024"):
    page.goto(BASE + "/login.html")
    page.fill("#em", email)
    page.fill("#pw", password)
    page.click("#loginbtn")
    page.wait_for_url(re.compile(r".*/index\.html.*"), timeout=10000)
    expect(page.locator("#grid .card").first).to_be_visible()


def prepare_accounts():
    """The demo people can't sign in on a real site; this test needs some of them to, and a moderator."""
    db = sqlite3.connect(os.path.join(WORK, "e2e.db"))
    hashed = generate_password_hash("GIKI@2024")
    db.execute("UPDATE users SET password_hash = ? WHERE email LIKE '%@demo.invalid'", (hashed,))
    db.execute("INSERT INTO users (email, name, dept, year, password_hash, role, created_at) "
               "VALUES ('moderator.one@giki.edu.pk', 'Test Moderator', 'CS', 4, ?, 'moderator', '2026-01-01T00:00:00Z')",
               (hashed,))
    db.commit()
    db.close()


server = start_server()
prepare_accounts()
try:
  with sync_playwright() as p:
      browser = p.chromium.launch(channel="chrome", headless=HEADLESS)

      # ------------------------------------------------------------ buyer: Asaad
      ctx = browser.new_context(viewport={"width": 1280, "height": 860})
      page = ctx.new_page()
      watch(page, "asaad")

      step("help and rules are readable without signing in")
      page.goto(BASE + "/help.html")
      expect(page.locator("#prohibited .ban-list span")).to_have_count(9)
      expect(page.locator("#points")).to_contain_text("Library Entrance")
      expect(page.locator(".nav-sell")).to_have_text("Sign In")
      shot(page, "00-help")
      page.goto(BASE + "/rules.html#privacy")
      expect(page.locator("#privacy")).to_be_in_viewport()

      step("unauthenticated visit redirects to login with ?next")
      page.goto(BASE + "/profile.html")
      page.wait_for_url(re.compile(r".*/login\.html\?next=.*profile"))
      shot(page, "01-login")

      step("wrong password shows error")
      page.fill("#em", "asaad.arfan@giki.edu.pk")
      page.fill("#pw", "wrongpass1")
      page.click("#loginbtn")
      expect(page.locator("#aerr")).to_contain_text("Incorrect email or password")

      step("demo account fill + sign in follows ?next")
      page.click(".demo-row >> nth=0")
      page.click("#loginbtn")
      page.wait_for_url(re.compile(r".*/profile\.html"))
      expect(page.locator("#profnm")).to_contain_text("Asaad Arfan")

      step("home grid, nav avatar, unread badge")
      page.goto(BASE + "/index.html")
      expect(page.locator("#grid .card")).to_have_count(12)
      expect(page.locator("#avbtn")).to_have_text("AA")
      expect(page.locator("#msgbdg")).to_have_text("1")
      expect(page.locator("#rescnt")).to_have_text("12 listings")
      shot(page, "02-home")

      step("search, category, sort, available filter")
      page.fill("#navq", "keyboard")
      expect(page.locator("#grid .card")).to_have_count(1)
      expect(page.locator("#qchip")).to_be_visible()
      assert "q=keyboard" in page.url
      page.click("#qclear")
      expect(page.locator("#grid .card")).to_have_count(12)
      page.fill("#navq", "unicycle")
      expect(page.locator("#grid a[href='wanted.html?title=unicycle']")).to_be_visible()
      page.click("#qclear")
      page.click("[data-cat='Textbooks']")
      expect(page.locator("#grid .card")).to_have_count(3)
      page.click("[data-cat='All']")
      page.select_option("#sortsel", "price_asc")
      expect(page.locator("#grid .card .cp").first).to_have_text("Rs. 350")
      page.check("#availonly")
      expect(page.locator("#grid .card")).to_have_count(11)
      page.uncheck("#availonly")
      page.select_option("#sortsel", "newest")

      step("condition, price range and pickup filters stay in the address")
      page.select_option("#fcond", "Good")
      page.fill("#fmin", "100")
      page.fill("#fmax", "2000")
      page.select_option("#fspot", "Cafe")
      expect(page).to_have_url(re.compile(r"condition=Good.*min_price=100.*max_price=2000.*spot=Cafe"))
      expect(page.locator("#grid .card .bdg").first).to_have_text("Good")
      filtered = page.locator("#grid .card").count()
      assert 0 < filtered < 12, filtered
      page.reload()  # the filters come back from the address
      expect(page.locator("#fcond")).to_have_value("Good")
      expect(page.locator("#grid .card")).to_have_count(filtered)
      page.fill("#fmin", "3000")
      expect(page.locator("#ferr")).to_contain_text("minimum price can't be higher")
      page.click("#fclear")
      expect(page.locator("#grid .card")).to_have_count(12)
      expect(page.locator("#fclear")).to_be_hidden()

      step("save a listing from the grid")
      lamp = page.locator(".card", has_text="Study Desk Lamp")
      lamp.locator("[data-save]").click()
      expect(page.locator(".tos").last).to_contain_text("Saved to watchlist")
      expect(lamp.locator("[data-save]")).to_have_class(re.compile("saved"))
      page.locator(".card", has_text="Basketball").locator("[data-save]").click()  # hidden by the admin later

      step("ratings popup from a card")
      page.locator(".card", has_text="Arduino").locator("[data-ratings]").click()
      expect(page.locator("#revp-mdl")).to_have_class(re.compile("open"))
      expect(page.locator("#revp-body .rating-item")).to_have_count(7)
      expect(page.locator("#revp-meta")).to_contain_text("7 ratings")
      page.keyboard.press("Escape")
      expect(page.locator("#revp-mdl")).not_to_have_class(re.compile("open"))

      step("listing detail")
      lamp.click()
      page.wait_for_url(re.compile(r".*listing-detail\.html\?id=\d+"))
      expect(page.locator("h1")).to_contain_text("Study Desk Lamp")
      expect(page.locator("#savbtndet")).to_contain_text("Saved")
      expect(page.locator("#bccat")).to_have_text("Furniture")
      expect(page.locator(".safety")).to_contain_text("Meet in a public place")
      shot(page, "03-detail")

      step("report listing")
      page.click("[data-act='report']")
      page.select_option("#rep-reason", "Inaccurate description")
      page.fill("#rep-details", "Lamp <b>flickers</b>")
      page.click("#rep-submit")
      toast(page, "Report submitted (R-0002)")
      expect(page.locator("text=You reported this listing")).to_be_visible()

      step("chat with seller -> messages page")
      page.click("[data-act='chat']")
      page.wait_for_url(re.compile(r".*messages\.html\?c=\d+"))
      expect(page.locator("#cpan")).to_contain_text("Saad Khan")
      expect(page.locator("#cpan .safety")).to_contain_text("Library Entrance")
      page.click("[data-quick='Hi! Is this still available?']")
      expect(page.locator(".msg.out .mb").last).to_have_text("Hi! Is this still available?")
      page.fill("#msgin", "<script>alert(1)</script> is it LED?")
      page.press("#msgin", "Enter")
      expect(page.locator(".msg.out .mb").last).to_have_text("<script>alert(1)</script> is it LED?")

      step("propose a meetup")
      page.click("#meetbtn")
      expect(page.locator("#meet-mdl")).to_have_class(re.compile("open"))
      page.click("#spot-pick [data-spot='TUC']")
      page.click("#meet-submit")
      expect(page.locator(".meet-card").last).to_contain_text("TUC")
      expect(page.locator(".meet-card").last).to_contain_text("Waiting for a reply")
      shot(page, "04-messages")

      step("open seeded conversation clears unread badge; no rating before a sale")
      page.locator(".citem", has_text="Usman Tariq").click()
      expect(page.locator(".msg.in .mb").last).to_contain_text("Rs. 750")
      expect(page.locator("#msgbdg")).to_be_hidden()
      expect(page.locator("#revbtn")).to_have_count(0)
      expect(page.locator("#cpan .chd")).not_to_contain_text("@")  # the other person's email isn't shown

      step("rate the seller of a sold item, once")
      page.locator(".citem", has_text="Hamza Iqbal").click()
      page.click("#revbtn")
      expect(page.locator("#rv-about")).to_contain_text("as the seller of")
      page.click("#rv-submit")
      expect(page.locator("#rv-stars-e")).to_be_visible()
      page.click("#rev-mdl .rv-star[data-v='4']")
      page.fill("#rv-txt", "Fair price, polite.")
      page.click("#rv-submit")
      toast(page, "your rating was saved")
      expect(page.locator("#cpan .chd")).to_contain_text("You rated")
      expect(page.locator("#revbtn")).to_have_count(0)

      step("create a listing through the wizard")
      page.goto(BASE + "/create-listing.html")
      page.click("[data-step='2']")
      expect(page.locator("#ecat")).to_be_visible()  # validation blocks step 2
      page.select_option("#icat", "Electronics")
      page.fill("#ititl", "Noise Cancelling Headphones")
      page.fill("#idesc", "Sony")
      page.select_option("#icond", "Like New")
      page.click("[data-step='2']")
      expect(page.locator("#edesc")).to_contain_text("at least 10 characters")
      page.fill("#idesc", "Pick up from Hostel 9 room 214")
      expect(page.locator("#desc-warn")).to_have_class(re.compile("hit"))
      page.fill("#idesc", "Sony WH-1000XM4.\nComes with case.")
      expect(page.locator("#desc-warn")).not_to_have_class(re.compile("hit"))
      page.select_option("#icond", "Like New")
      expect(page.locator("#ptitl")).to_have_text("Noise Cancelling Headphones")
      expect(page.locator("#draftbar")).to_be_visible()
      page.click("[data-step='2']")
      page.click("[data-step='3']")
      expect(page.locator("#ephoto")).to_be_visible()
      page.set_input_files("#fileInput", GIF)
      toast(page, "isn't a JPEG or PNG photo")
      expect(page.locator("#thumbs .thmb.ok")).to_have_count(0)
      page.set_input_files("#fileInput", IMG)
      expect(page.locator("#thumbs .thmb.ok")).to_have_count(1)
      page.fill("#ipric", "12000")
      page.check("#ineg")
      page.click("[data-step='3']")
      expect(page.locator("#durwrap")).to_contain_text("30")
      page.click("#pbtn")
      expect(page.locator("#espot")).to_be_visible()
      page.click("#ssel [data-spot='Cafe']")
      page.fill("#custspot", "Block C Gate")
      page.click("#addspot")
      expect(page.locator("#ssel .spop.sel")).to_have_count(2)
      expect(page.locator("#sumcon")).to_contain_text("Rs. 12,000 (negotiable)")
      expect(page.locator("#sumcon")).to_contain_text("Listed for: 30 days")
      shot(page, "05-create")
      page.click("#pbtn")
      expect(page.locator("#ban-mdl")).to_have_class(re.compile("open"))  # only before the first listing
      expect(page.locator("#ban-list")).to_contain_text("Weapons")
      page.wait_for_timeout(300)
      shot(page, "05b-prohibited")
      page.click("#ban-ok")
      expect(page.locator("#ok-mdl")).to_have_class(re.compile("open"))
      page.click("#ok-view")
      page.wait_for_url(re.compile(r".*listing-detail\.html\?id=\d+"))
      expect(page.locator("h1")).to_have_text("Noise Cancelling Headphones")
      expect(page.locator("text=Your Listing")).to_be_visible()
      expect(page.locator(".dimg img")).to_have_attribute("src", re.compile(r"^/uploads/.+\.jpg$"))
      expect(page.locator(".dpr .neg-chip")).to_have_text("Negotiable")
      new_url = page.url

      step("draft was cleared after publishing")
      page.goto(BASE + "/create-listing.html")
      expect(page.locator("#ititl")).to_have_value("")

      step("edit the listing (change price, add second photo)")
      page.goto(new_url)
      page.click("text=Edit Listing")
      page.wait_for_url(re.compile(r".*create-listing\.html\?edit=\d+"))
      expect(page.locator("#ititl")).to_have_value("Noise Cancelling Headphones")
      page.click("[data-step='2']")
      expect(page.locator("#thumbs .thmb.ok")).to_have_count(1)
      page.set_input_files("#fileInput", IMG)
      expect(page.locator("#thumbs .thmb.ok")).to_have_count(2)
      page.fill("#ipric", "11000")
      page.click("[data-step='3']")
      page.click("#pbtn")
      expect(page.locator("#ok-title")).to_have_text("Changes Saved!")
      page.click("#ok-view")
      expect(page.locator(".dpr")).to_have_text("Rs. 11,000 Negotiable")
      expect(page.locator(".thgitem")).to_have_count(2)

      step("profile: my listings, mark sold, saved tab, ratings tab")
      page.goto(BASE + "/profile.html#listings")
      card = page.locator("#mygrid .card", has_text="Noise Cancelling")
      card.locator("[data-act='reserve']").click()
      toast(page, "Marked as reserved")
      expect(card.locator(".res-tag")).to_be_visible()
      expect(page.locator("#mylistcnt")).to_have_text("1")
      card.locator("[data-act='release']").click()
      toast(page, "Available again")
      expect(card.locator(".res-tag")).to_have_count(0)
      card.locator("[data-act='sold']").click()
      page.click("#cf-ok")
      toast(page, "Marked as sold")
      expect(card.locator(".sold-ov")).to_be_visible()
      expect(card.locator("[data-act]")).to_have_count(1)  # sold is final: only Delete is left
      expect(page.locator("#soldcnt")).to_have_text("1")
      page.click("#tab-saved")
      expect(page.locator("#savedgrid .card")).to_have_count(2)
      page.locator("#savedgrid .card", has_text="Study Desk Lamp").locator("[data-save]").click()
      expect(page.locator("#savedgrid .card")).to_have_count(1)
      page.click("#tab-ratings")
      expect(page.locator("#revlist .rating-item")).to_have_count(4)
      expect(page.locator("#revlist")).to_contain_text("As a buyer")
      expect(page.locator("#revlist [data-del-rating]")).to_have_count(0)  # only administrators delete
      shot(page, "06-profile")

      step("public profile of another seller")
      page.goto(BASE + "/profile.html?id=3")
      expect(page.locator("#profnm")).to_have_text("Usman Tariq")
      expect(page.locator("#tab-saved")).to_be_hidden()
      expect(page.locator("#mygrid .card")).to_have_count(1)
      page.click("#tab-ratings")
      expect(page.locator("#revlbl")).to_contain_text("7 ratings")
      expect(page.locator("#revthis")).to_have_count(0)  # ratings come from a sold trade, not from the profile

      step("settings: update profile name")
      page.goto(BASE + "/settings.html")
      expect(page.locator("#s-email")).to_have_value("asaad.arfan@giki.edu.pk")
      page.fill("#s-name", "Asaad Arfan Khan")
      page.fill("#s-bio", "CS junior, selling books.")
      expect(page.locator("#s-phone-vis")).to_be_disabled()
      page.fill("#s-phone", "0300 1234567")
      page.check("#s-phone-vis")
      page.click("#s-save")
      toast(page, "Profile saved")
      page.click("#avbtn")
      expect(page.locator("#avnm")).to_have_text("Asaad Arfan Khan")
      expect(page.locator("#avadmin")).to_be_hidden()
      shot(page, "07-settings")

      step("a normal user can't open the moderation page")
      page.goto(BASE + "/admin.html")
      expect(page.locator("text=Moderators only")).to_be_visible()

      step("clear-out sale: create with own listing, open it, edit it")
      page.goto(BASE + "/clear-outs.html")
      expect(page.locator("#sales .card")).to_have_count(1)  # the demo one
      page.click("#newbtn")
      expect(page.locator("#f-pick")).to_contain_text("no listings for sale")  # the only one is sold
      page.click("[data-close='sale-mdl']")
      page.goto(BASE + "/create-listing.html")
      page.select_option("#icat", "Furniture")
      page.fill("#ititl", "Bookshelf")
      page.fill("#idesc", "Three shelves, solid wood.")
      page.select_option("#icond", "Good")
      page.click("[data-step='2']")
      page.set_input_files("#fileInput", IMG)
      expect(page.locator("#thumbs .thmb.ok")).to_have_count(1)
      page.fill("#ipric", "3000")
      page.click("[data-step='3']")
      page.click("#ssel [data-spot='TUC']")
      page.click("#pbtn")  # no prohibited-items dialog this time
      expect(page.locator("#ok-mdl")).to_have_class(re.compile("open"))
      page.goto(BASE + "/clear-outs.html")
      page.click("#newbtn")
      page.click("#f-save")
      expect(page.locator("#f-tag-e")).to_be_visible()
      expect(page.locator("#f-pick-e")).to_be_visible()
      page.fill("#f-tag", "Leaving Hostel 5")
      page.check("#f-pick input")
      shot(page, "11-clearout-form")
      page.click("#f-save")
      page.wait_for_url(re.compile(r".*clear-outs\.html\?id=\d+"))
      expect(page.locator("#sale-tag")).to_contain_text("Leaving Hostel 5")
      expect(page.locator("#sale-grid .card")).to_have_count(1)
      page.click("#editbtn")
      expect(page.locator("#f-pick input")).to_be_checked()
      page.fill("#f-tag", "Leaving in June")
      page.click("#f-save")
      expect(page.locator("#sale-tag")).to_contain_text("Leaving in June")
      shot(page, "12-clearout")

      step("wanted post: create from an empty search, refused for a prohibited item")
      page.goto(BASE + "/wanted.html?title=unicycle")
      expect(page.locator("#w-title")).to_have_value("unicycle")
      page.fill("#w-title", "Vodka")
      page.click("#w-save")
      expect(page.locator("#w-title-e")).to_contain_text("prohibited")
      page.fill("#w-title", "unicycle")
      page.fill("#w-price", "9000")
      page.click("#w-save")
      expect(page.locator("#posts .card")).to_have_count(3)
      shot(page, "13-wanted")

      # ------------------------------------------------------------ seller: Saad
      step("seller sees new chat as unread and accepts the meetup")
      ctx2 = browser.new_context(viewport={"width": 1280, "height": 860})
      p2 = ctx2.new_page()
      watch(p2, "saad")
      login(p2, "saad.khan@demo.invalid")
      expect(p2.locator("#msgbdg")).to_have_text("1")
      p2.goto(BASE + "/messages.html")
      item = p2.locator(".citem", has_text="Asaad Arfan Khan")
      expect(item.locator(".cnt-bdg")).to_be_visible()
      item.click()
      expect(p2.locator(".msg.in .mb").last).to_contain_text("<script>")
      shot(p2, "14-seller-chat")
      p2.click("[data-meet='accept']")
      expect(p2.locator(".meet-card").last).to_contain_text("Confirmed")
      p2.fill("#msgin", "See you there!")
      p2.press("#msgin", "Enter")

      step("buyer's open chat updates by polling")
      page.goto(BASE + "/messages.html")
      page.locator(".citem", has_text="Saad Khan").click()
      expect(page.locator(".msg.in .mb").last).to_have_text("See you there!", timeout=10000)
      expect(page.locator(".meet-card").last).to_contain_text("Confirmed")
      p2.fill("#msgin", "Polling check")
      p2.press("#msgin", "Enter")
      expect(page.locator(".msg.in .mb").last).to_have_text("Polling check", timeout=10000)

      step("another student answers the wanted post and sees the buyer's phone")
      p2.goto(BASE + "/wanted.html")
      p2.locator("#posts .card", has_text="unicycle").locator("[data-offer]").click()
      p2.wait_for_url(re.compile(r".*messages\.html\?c=\d+"))
      expect(p2.locator("#cpan")).to_contain_text("Wanted: unicycle")
      p2.click("[data-quick]")
      expect(p2.locator(".msg.out .mb").last).to_contain_text("Are you still looking?")
      p2.locator("#cpan .chd a").first.click()
      expect(p2.locator("#profphone")).to_contain_text("03001234567")

      step("report a user")
      p2.click("#repthis")
      p2.select_option("#rep-reason", "Fake profile")
      p2.click("#rep-submit")
      toast(p2, "Report submitted (R-0003)")
      expect(p2.locator("#repthis")).to_be_disabled()
      shot(p2, "15-public-profile")

      step("author closes the wanted post")
      page.goto(BASE + "/wanted.html")
      page.locator("#posts .card", has_text="unicycle").locator("[data-close-post]").click()
      page.click("#cf-ok")
      expect(page.locator("#posts .card")).to_have_count(2)
      expect(page.locator("#mine")).to_contain_text("unicycle")

      # ------------------------------------------------------------ moderator
      step("moderator: reports and listings only; dismisses a report with a reason")
      mctx2 = browser.new_context(viewport={"width": 1280, "height": 860})
      pm = mctx2.new_page()
      watch(pm, "moderator")
      login(pm, "moderator.one@giki.edu.pk")
      pm.click("#avbtn")
      expect(pm.locator("#avadmin")).to_contain_text("Moderation")
      pm.click("#avadmin")
      expect(pm.locator("#tab-users")).to_be_hidden()
      expect(pm.locator("#rep-body tr")).to_have_count(3)
      shot(pm, "16-moderator")
      row = pm.locator("#rep-body tr", has_text="Fake profile")
      row.locator("[data-decide]").click()
      expect(pm.locator("#dec-hide-wrap")).to_be_hidden()  # a person can't be hidden, only suspended
      pm.click("#dec-submit")
      expect(pm.locator("#dec-action-e")).to_be_visible()
      expect(pm.locator("#dec-note-e")).to_be_visible()
      pm.click("[data-close='dec-mdl']")
      decide(pm, row, "dismiss", "Real student")
      expect(pm.locator("#rep-body tr")).to_have_count(2)

      # ------------------------------------------------------------ admin
      step("admin: reports, users, listings moderation")
      ctx3 = browser.new_context(viewport={"width": 1280, "height": 860})
      p3 = ctx3.new_page()
      watch(p3, "admin")
      login(p3, "admin@giki.edu.pk", "Admin@2024")
      p3.click("#avbtn")
      p3.click("#avadmin")
      p3.wait_for_url(re.compile(r".*admin\.html"))
      expect(p3.locator("#rep-body tr")).to_have_count(2)
      shot(p3, "08-admin")
      row = p3.locator("#rep-body tr", has_text="Study Desk Lamp")
      expect(row).to_contain_text("<b>flickers</b>")  # escaped, shown literally
      decide(p3, row, "dismiss", "Lamp is fine")
      expect(p3.locator("#rep-body tr", has_text="Basketball")).to_have_count(1)
      expect(p3.locator("#rep-body tr")).to_have_count(1)
      p3.locator("#rep-body [data-decide]").click()
      p3.wait_for_timeout(300)
      shot(p3, "17-decision")
      p3.click("[data-close='dec-mdl']")
      decide(p3, p3.locator("#rep-body tr"), "uphold", "Wrong photo", hide=True)
      expect(p3.locator("#rep-body")).to_contain_text("No reports here")
      p3.select_option("#rep-status", "upheld")
      expect(p3.locator("#rep-body tr")).to_contain_text("Wrong photo")
      expect(p3.locator("#rep-body tr")).to_contain_text("1 upheld report")
      p3.click("#tab-users")
      p3.fill("#user-q", "saad.khan")
      expect(p3.locator("#user-body tr", has_text="saad.khan@demo.invalid")).to_have_count(1)
      expect(p3.locator("#user-body tr")).to_have_count(1)
      p3.locator("#user-body [data-status='suspended']").click()
      p3.click("#cf-ok")
      expect(p3.locator("#user-body tr")).to_contain_text("Suspended")
      p3.click("#tab-listings")
      p3.fill("#lst-q", "Noise")
      expect(p3.locator("#lst-body tr", has_text="Noise Cancelling")).to_have_count(1)
      expect(p3.locator("#lst-body tr")).to_have_count(1)
      p3.click("#lst-body [data-remove]")
      p3.fill("#ask-in", "Test removal")
      p3.click("#ask-submit")
      expect(p3.locator("#lst-body tr")).to_contain_text("Hidden")

      step("suspended seller is signed out on next request")
      p2.reload()
      p2.wait_for_url(re.compile(r".*login\.html.*"))

      step("owner sees removed notice on their listing")
      page.goto(new_url)
      expect(page.locator(".note-er")).to_contain_text("removed by a moderator: Test removal")
      expect(page.locator("text=Edit Listing")).to_have_count(0)

      step("admin restores listing and reactivates seller")
      p3.click("#lst-body [data-restore]")
      expect(p3.locator("#lst-body tr")).to_contain_text("Sold")  # as it was before
      p3.click("#tab-users")
      p3.fill("#user-q", "saad.khan")
      p3.locator("#user-body [data-status='active']").click()
      p3.click("#cf-ok")
      expect(p3.locator("#user-body tr .ba")).to_have_text("Active")

      step("admin: role change, categories, audit trail")
      p3.locator("#user-body [data-role]").select_option("moderator")
      p3.click("#cf-ok")
      toast(p3, "User updated")
      expect(p3.locator("#user-body [data-role]")).to_have_value("moderator")
      p3.click("#tab-categories")
      p3.fill("#cat-icon", "🚲")
      p3.fill("#cat-name", "Bicycles")
      p3.click("#catform button")
      row = p3.locator("#cat-body tr", has_text="Bicycles")
      row.locator("[data-cat-rename]").click()
      p3.fill("#ask-in", "Bikes")
      p3.click("#ask-submit")
      row = p3.locator("#cat-body tr", has_text="Bikes")
      row.locator("[data-cat-active]").click()
      expect(row).to_contain_text("Inactive")
      shot(p3, "18-categories")
      p3.click("#tab-audit")
      expect(p3.locator("#aud-body tr").first).to_contain_text("Deactivated category")
      expect(p3.locator("#aud-body")).to_contain_text("Test Moderator")
      shot(p3, "19-audit")
      p3.select_option("#aud-area", "auth")
      expect(p3.locator("#aud-body tr").first).to_contain_text("wrong password")

      step("weekly figures on the admin page")
      p3.click("#tab-reports")
      expect(p3.locator("#stats .stat-hd")).to_contain_text("This week")
      expect(p3.locator("#stats")).to_contain_text("New users")

      step("a saved listing that was hidden shows as unavailable")
      page.goto(BASE + "/profile.html#saved")
      gone = page.locator("#savedgrid .card.gone")
      expect(gone).to_contain_text("Basketball Official Size")
      expect(gone).to_contain_text("no longer available")
      expect(page.locator("#savedlbl")).to_contain_text("1 no longer available")
      shot(page, "25-saved-unavailable")
      gone.locator("[data-save]").click()
      expect(page.locator("#savedgrid .card")).to_have_count(0)

      step("delete listing from detail page")
      page.goto(new_url)
      page.click("[data-act='delete']")
      page.click("#cf-ok")
      page.wait_for_url(re.compile(r".*profile\.html#listings"))
      expect(page.locator("#mygrid .card")).to_have_count(1)

      step("sign out")
      page.click("#avbtn")
      page.click("#avout")
      page.wait_for_url(re.compile(r".*login\.html"))
      page.goto(BASE + "/index.html")
      page.wait_for_url(re.compile(r".*login\.html.*"))

      # ------------------------------------------------------------ registration + reset
      step("register a new account")
      ctx4 = browser.new_context(viewport={"width": 1280, "height": 860})
      p4 = ctx4.new_page()
      watch(p4, "newuser")
      p4.goto(BASE + "/login.html")
      p4.click("#regbtn")
      p4.fill("#rnm", "Test Student")
      p4.fill("#rem", "test.student@gmail.com")
      p4.fill("#rpw", "short")
      p4.fill("#rpw2", "short")
      p4.click("#regsubmit")
      expect(p4.locator("#rem-e")).to_contain_text("GIKI email")
      expect(p4.locator("#rpw-e")).to_contain_text("8 characters")
      p4.fill("#rem", "test.student@giki.edu.pk")
      p4.select_option("#rdept", "EE")
      p4.select_option("#ryr", "2")
      p4.fill("#rpw", "student123")
      p4.fill("#rpw2", "student123")
      p4.click("#regsubmit")
      expect(p4.locator("#rterms-e")).to_contain_text("privacy notice")
      shot(p4, "20-register")
      p4.check("#rterms")
      p4.click("#regsubmit")
      expect(p4.locator("#codenote")).to_contain_text("Your code is")
      code = re.search(r"\d{6}", p4.locator("#codenote").inner_text()).group()
      expect(p4.locator("#resendbtn")).to_be_disabled()
      shot(p4, "21-code")

      step("leaving before the code is entered: sign-in asks for it")
      p4.reload()
      p4.fill("#em", "test.student@giki.edu.pk")
      p4.fill("#pw", "student123")
      p4.click("#loginbtn")
      expect(p4.locator("#codetext")).to_contain_text("test.student@giki.edu.pk")
      p4.fill("#rcode", f"{(int(code) + 1) % 1000000:06d}")
      p4.click("#codesubmit")
      expect(p4.locator("#rcode-e")).to_contain_text("4 attempts left")
      p4.fill("#rcode", code)
      p4.click("#codesubmit")
      expect(p4.locator("#okmsg")).to_contain_text("verified")
      expect(p4.locator("#em")).to_have_value("test.student@giki.edu.pk")
      p4.fill("#pw", "student123")
      p4.click("#loginbtn")
      p4.wait_for_url(re.compile(r".*/index\.html"))
      expect(p4.locator("#avbtn")).to_have_text("TS")
      p4.goto(BASE + "/messages.html")
      expect(p4.locator("#clist")).to_contain_text("No conversations yet")
      p4.goto(BASE + "/profile.html")
      expect(p4.locator("#mygrid")).to_contain_text("No listings yet")

      step("five wrong passwords lock the account; the message offers a reset")
      ctx5 = browser.new_context(viewport={"width": 1280, "height": 860})
      p5 = ctx5.new_page()
      watch(p5, "reset")
      p5.goto(BASE + "/login.html")
      for _ in range(5):
          p5.fill("#em", "test.student@giki.edu.pk")
          p5.fill("#pw", "Wrong-pass9")
          p5.click("#loginbtn")
          expect(p5.locator("#loginbtn")).to_be_enabled()
      expect(p5.locator("#aerr")).to_contain_text("locked for 15 more minutes")
      p5.fill("#em", "test.student@giki.edu.pk")
      p5.fill("#pw", "student123")  # even the right password is refused now
      p5.click("#loginbtn")
      expect(p5.locator("#aerr")).to_contain_text("locked")
      shot(p5, "26-locked")

      step("forgot password -> emailed code -> new password -> sign in")
      p5.click("#aerr [data-open-forgot]")
      expect(p5.locator("#fpem")).to_have_value("test.student@giki.edu.pk")
      p5.click("#fpsubmit")
      expect(p5.locator("#fptext")).to_contain_text("expires in 15 minutes")
      expect(p5.locator("#fpnote")).to_contain_text("Your code is")
      expect(p5.locator("#fpresend")).to_be_disabled()
      reset_code = re.search(r"\d{6}", p5.locator("#fpnote").inner_text()).group()
      p5.fill("#fpcode", f"{(int(reset_code) + 1) % 1000000:06d}")
      p5.fill("#fppw", "newpass123")
      p5.fill("#fppw2", "newpass123")
      p5.click("#fpcodesubmit")
      expect(p5.locator("#fpcode-e")).to_contain_text("Wrong or expired")
      shot(p5, "27-reset-code")
      p5.fill("#fpcode", reset_code)
      p5.click("#fpcodesubmit")
      expect(p5.locator("#okmsg")).to_contain_text("password was changed")
      p4.reload()  # the old session was revoked
      p4.wait_for_url(re.compile(r".*login\.html.*"))
      login(p5, "test.student@giki.edu.pk", "newpass123")  # the reset also ended the lock

      step("request account deletion, admin completes it")
      p5.goto(BASE + "/settings.html")
      p5.fill("#del-pw", "newpass123")
      p5.click("#del-btn")
      p5.click("#cf-ok")
      expect(p5.locator("#del-ref")).to_have_text(re.compile(r"DEL-[2-9A-Z]{8}"))
      p5.locator("#delform").scroll_into_view_if_needed()
      shot(p5, "22-deletion-request")
      p3.click("#tab-deletions")
      expect(p3.locator("#del-body tr")).to_contain_text("Test Student")
      shot(p3, "23-deletions")
      p3.click("#del-body [data-complete]")
      p3.click("#cf-ok")
      expect(p3.locator("#del-body tr")).to_contain_text("Deleted user")
      p5.reload()
      p5.wait_for_url(re.compile(r".*login\.html.*"))

      # ------------------------------------------------------------ mobile
      step("mobile layout: messages list -> thread -> back")
      mctx = browser.new_context(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True)
      mp = mctx.new_page()
      watch(mp, "mobile")
      login(mp, "usman.tariq@demo.invalid")
      shot(mp, "09-mobile-home")
      mp.goto(BASE + "/messages.html")
      expect(mp.locator("#clist")).to_be_visible()
      mp.locator(".citem").first.click()
      expect(mp.locator("#clist")).to_be_hidden()
      expect(mp.locator("#msgin")).to_be_visible()
      shot(mp, "10-mobile-chat")
      for name in ("clear-outs", "wanted", "help"):
          mp.goto(f"{BASE}/{name}.html")
          expect(mp.locator("h1:visible")).to_have_count(1)
          mp.wait_for_timeout(300)
          shot(mp, "24-mobile-" + name)
          assert mp.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), name + " scrolls sideways"
      mp.goto(BASE + "/messages.html")
      mp.locator(".citem").first.click()
      mp.click("#backbtn")
      expect(mp.locator("#clist")).to_be_visible()

      step("404 page for unknown routes")
      mp.goto(BASE + "/does-not-exist")
      expect(mp.locator("h1")).to_have_text("Page not found")

      browser.close()

finally:
    server.terminate()
    server.wait(timeout=10)
    shutil.rmtree(WORK, ignore_errors=True)

if errors:
    print("\nJS ERRORS:")
    for e in errors:
        print("  ", e)
    sys.exit(1)
print(f"\nALL {step_no[0]} E2E STEPS PASSED, no JS errors.")
