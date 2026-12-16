"""End-to-end browser test of the whole app (optional; not run by pytest).

Starts its own server on a throwaway database, drives the real UI in Chrome
through every major flow, and fails on any assertion or JavaScript error.

    pip install playwright        # uses your installed Google Chrome
    python tests/e2e_browser.py   # add --show to watch it run
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 5099
BASE = f"http://127.0.0.1:{PORT}"
HEADLESS = "--show" not in sys.argv
WORK = tempfile.mkdtemp(prefix="giki_e2e_")
OUT = os.path.join(WORK, "shots")
os.makedirs(OUT, exist_ok=True)
IMG = os.path.join(WORK, "upload.png")
buf = io.BytesIO()
Image.new("RGB", (900, 600), (40, 120, 200)).save(IMG, "PNG")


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


def login(page, email, password="GIKI@2024"):
    page.goto(BASE + "/login.html")
    page.fill("#em", email)
    page.fill("#pw", password)
    page.click("#loginbtn")
    page.wait_for_url(re.compile(r".*/index\.html.*"), timeout=10000)
    expect(page.locator("#grid .card").first).to_be_visible()


server = start_server()
try:
  with sync_playwright() as p:
      browser = p.chromium.launch(channel="chrome", headless=HEADLESS)

      # ------------------------------------------------------------ buyer: Asaad
      ctx = browser.new_context(viewport={"width": 1280, "height": 860})
      page = ctx.new_page()
      watch(page, "asaad")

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
      page.click("[data-cat='Textbooks']")
      expect(page.locator("#grid .card")).to_have_count(3)
      page.click("[data-cat='All']")
      page.select_option("#sortsel", "price_asc")
      expect(page.locator("#grid .card .cp").first).to_have_text("Rs. 350")
      page.check("#availonly")
      expect(page.locator("#grid .card")).to_have_count(11)
      page.uncheck("#availonly")
      page.select_option("#sortsel", "newest")

      step("save a listing from the grid")
      lamp = page.locator(".card", has_text="Study Desk Lamp")
      lamp.locator("[data-save]").click()
      expect(page.locator(".tos").last).to_contain_text("Saved to watchlist")
      expect(lamp.locator("[data-save]")).to_have_class(re.compile("saved"))

      step("reviews popup from a card")
      page.locator(".card", has_text="Arduino").locator("[data-reviews]").click()
      expect(page.locator("#revp-mdl")).to_have_class(re.compile("open"))
      expect(page.locator("#revp-body > div")).to_have_count(7)
      page.keyboard.press("Escape")
      expect(page.locator("#revp-mdl")).not_to_have_class(re.compile("open"))

      step("listing detail")
      lamp.click()
      page.wait_for_url(re.compile(r".*listing-detail\.html\?id=\d+"))
      expect(page.locator("h1")).to_contain_text("Study Desk Lamp")
      expect(page.locator("#savbtndet")).to_contain_text("Saved")
      expect(page.locator("#bccat")).to_have_text("Furniture")
      shot(page, "03-detail")

      step("report listing")
      page.click("[data-act='report']")
      page.select_option("#rep-reason", "Inaccurate description")
      page.fill("#rep-details", "Lamp <b>flickers</b>")
      page.click("#rep-submit")
      expect(page.locator(".tos").last).to_contain_text("Report submitted")
      expect(page.locator("text=You reported this listing")).to_be_visible()

      step("chat with seller -> messages page")
      page.click("[data-act='chat']")
      page.wait_for_url(re.compile(r".*messages\.html\?c=\d+"))
      expect(page.locator("#cpan")).to_contain_text("Saad Khan")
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

      step("open seeded conversation clears unread badge, review seller")
      page.locator(".citem", has_text="Usman Tariq").click()
      expect(page.locator(".msg.in .mb").last).to_contain_text("Rs. 750")
      expect(page.locator("#msgbdg")).to_be_hidden()
      page.click("#revbtn")
      expect(page.locator("#rv-seller")).to_have_value("usman.tariq@giki.edu.pk")
      page.click("#rev-mdl .rv-star[data-v='4']")
      page.select_option("#rv-sat", "Good")
      page.fill("#rv-txt", "Fair price, polite.")
      page.click("#rv-submit")
      expect(page.locator(".tos").last).to_contain_text("Review submitted")

      step("review gating from nav: seller never contacted")
      page.click("#navrev")
      page.fill("#rv-seller", "sana.malik@giki.edu.pk")
      page.fill("#rv-prod", "Lab coat")
      page.click("#rev-mdl .rv-star[data-v='5']")
      page.click("#rv-submit")
      expect(page.locator(".tos.er").last).to_contain_text("only review sellers")
      page.keyboard.press("Escape")

      step("create a listing through the wizard")
      page.goto(BASE + "/create-listing.html")
      page.click("[data-step='2']")
      expect(page.locator("#ecat")).to_be_visible()  # validation blocks step 2
      page.select_option("#icat", "Electronics")
      page.fill("#ititl", "Noise Cancelling Headphones")
      page.fill("#idesc", "Sony WH-1000XM4.\nComes with case.")
      page.select_option("#icond", "Like New")
      expect(page.locator("#ptitl")).to_have_text("Noise Cancelling Headphones")
      expect(page.locator("#draftbar")).to_be_visible()
      page.click("[data-step='2']")
      page.click("[data-step='3']")
      expect(page.locator("#ephoto")).to_be_visible()
      page.set_input_files("#fileInput", IMG)
      expect(page.locator("#thumbs .thmb.ok")).to_have_count(1)
      page.fill("#ipric", "12000")
      page.click("[data-step='3']")
      page.click("#pbtn")
      expect(page.locator("#espot")).to_be_visible()
      page.click("#ssel [data-spot='Cafe']")
      page.fill("#custspot", "Block C Gate")
      page.click("#addspot")
      expect(page.locator("#ssel .spop.sel")).to_have_count(2)
      expect(page.locator("#sumcon")).to_contain_text("Rs. 12,000")
      shot(page, "05-create")
      page.click("#pbtn")
      expect(page.locator("#ok-mdl")).to_have_class(re.compile("open"))
      page.click("#ok-view")
      page.wait_for_url(re.compile(r".*listing-detail\.html\?id=\d+"))
      expect(page.locator("h1")).to_have_text("Noise Cancelling Headphones")
      expect(page.locator("text=Your Listing")).to_be_visible()
      expect(page.locator(".dimg img")).to_have_attribute("src", re.compile(r"^/uploads/.+\.jpg$"))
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
      expect(page.locator(".dpr")).to_have_text("Rs. 11,000")
      expect(page.locator(".thgitem")).to_have_count(2)

      step("profile: my listings, mark sold, saved tab, reviews tab")
      page.goto(BASE + "/profile.html#listings")
      card = page.locator("#mygrid .card", has_text="Noise Cancelling")
      card.locator("[data-act='sold']").click()
      page.click("#cf-ok")
      expect(page.locator(".tos").last).to_contain_text("Marked as sold")
      expect(page.locator("#mygrid .card", has_text="Noise Cancelling").locator(".sold-ov")).to_be_visible()
      expect(page.locator("#soldcnt")).to_have_text("1")
      page.locator("#mygrid .card", has_text="Noise Cancelling").locator("[data-act='relist']").click()
      page.click("#relist-submit")
      expect(page.locator(".tos").last).to_contain_text("live again")
      page.click("#tab-saved")
      expect(page.locator("#savedgrid .card")).to_have_count(1)
      page.locator("#savedgrid [data-save]").click()
      expect(page.locator("#savedgrid .card")).to_have_count(0)
      page.click("#tab-reviews")
      expect(page.locator("#revlist > div")).to_have_count(3)
      shot(page, "06-profile")

      step("public profile of another seller")
      page.goto(BASE + "/profile.html?id=6")
      expect(page.locator("#profnm")).to_have_text("Usman Tariq")
      expect(page.locator("#tab-saved")).to_be_hidden()
      expect(page.locator("#mygrid .card")).to_have_count(1)
      page.click("#tab-reviews")
      expect(page.locator("#revlist [data-del-review]")).to_have_count(1)  # my review is deletable

      step("settings: update profile name")
      page.goto(BASE + "/settings.html")
      expect(page.locator("#s-email")).to_have_value("asaad.arfan@giki.edu.pk")
      page.fill("#s-name", "Asaad Arfan Khan")
      page.fill("#s-bio", "CS junior, selling books.")
      page.click("#s-save")
      expect(page.locator(".tos").last).to_contain_text("Profile saved")
      page.click("#avbtn")
      expect(page.locator("#avnm")).to_have_text("Asaad Arfan Khan")
      expect(page.locator("#avadmin")).to_be_hidden()
      shot(page, "07-settings")

      step("non-admin sees 'Admins only' on admin page")
      page.goto(BASE + "/admin.html")
      expect(page.locator("text=Admins only")).to_be_visible()

      # ------------------------------------------------------------ seller: Saad
      step("seller sees new chat as unread and accepts the meetup")
      ctx2 = browser.new_context(viewport={"width": 1280, "height": 860})
      p2 = ctx2.new_page()
      watch(p2, "saad")
      login(p2, "saad.khan@giki.edu.pk")
      expect(p2.locator("#msgbdg")).to_have_text("1")
      p2.goto(BASE + "/messages.html")
      item = p2.locator(".citem", has_text="Asaad Arfan Khan")
      expect(item.locator(".cnt-bdg")).to_be_visible()
      item.click()
      expect(p2.locator(".msg.in .mb").last).to_contain_text("<script>")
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
      row.locator("[data-do='dismiss']").click()
      p3.click("#cf-ok")
      expect(p3.locator("#rep-body tr", has_text="Basketball")).to_have_count(1)
      expect(p3.locator("#rep-body tr")).to_have_count(1)
      p3.click("#tab-users")
      p3.fill("#user-q", "saad.khan")
      expect(p3.locator("#user-body tr", has_text="saad.khan@giki.edu.pk")).to_have_count(1)
      expect(p3.locator("#user-body tr")).to_have_count(1)
      p3.locator("#user-body [data-val='suspended']").click()
      p3.click("#cf-ok")
      expect(p3.locator("#user-body tr")).to_contain_text("Suspended")
      p3.click("#tab-listings")
      p3.fill("#lst-q", "Noise")
      expect(p3.locator("#lst-body tr", has_text="Noise Cancelling")).to_have_count(1)
      expect(p3.locator("#lst-body tr")).to_have_count(1)
      p3.click("#lst-body [data-remove]")
      p3.fill("#rm-reason", "Test removal")
      p3.click("#rm-submit")
      expect(p3.locator("#lst-body tr")).to_contain_text("Removed")

      step("suspended seller is signed out on next request")
      p2.reload()
      p2.wait_for_url(re.compile(r".*login\.html.*"))

      step("owner sees removed notice on their listing")
      page.goto(new_url)
      expect(page.locator(".note-er")).to_contain_text("removed by a moderator: Test removal")
      expect(page.locator("text=Edit Listing")).to_have_count(0)

      step("admin restores listing and reactivates seller")
      p3.click("#lst-body [data-restore]")
      expect(p3.locator("#lst-body tr")).to_contain_text("Active")
      p3.click("#tab-users")
      p3.fill("#user-q", "saad.khan")
      p3.locator("#user-body [data-val='active']").click()
      p3.click("#cf-ok")
      expect(p3.locator("#user-body tr")).to_contain_text("Active")

      step("delete listing from detail page")
      page.goto(new_url)
      page.click("[data-act='delete']")
      page.click("#cf-ok")
      page.wait_for_url(re.compile(r".*profile\.html#listings"))
      expect(page.locator("#mygrid .card")).to_have_count(0)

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
      p4.wait_for_url(re.compile(r".*/index\.html"))
      expect(p4.locator("#avbtn")).to_have_text("TS")
      p4.goto(BASE + "/messages.html")
      expect(p4.locator("#clist")).to_contain_text("No conversations yet")
      p4.goto(BASE + "/profile.html")
      expect(p4.locator("#mygrid")).to_contain_text("No listings yet")

      step("forgot password -> reset -> sign in with new password")
      ctx5 = browser.new_context(viewport={"width": 1280, "height": 860})
      p5 = ctx5.new_page()
      watch(p5, "reset")
      p5.goto(BASE + "/login.html")
      p5.fill("#em", "test.student@giki.edu.pk")
      p5.click("#forgotlnk")
      expect(p5.locator("#fpem")).to_have_value("test.student@giki.edu.pk")
      p5.click("#fpsubmit")
      link = p5.locator("#fpdone a")
      expect(link).to_be_visible()
      link.click()
      p5.wait_for_url(re.compile(r".*reset-password\.html\?token=.+"))
      expect(p5.locator("#who")).to_contain_text("test.student@giki.edu.pk")
      p5.fill("#np", "newpass123")
      p5.fill("#np2", "newpass123")
      p5.click("#rsbtn")
      expect(p5.locator("#okbar")).to_be_visible()
      p4.reload()  # the old session was revoked
      p4.wait_for_url(re.compile(r".*login\.html.*"))
      login(p5, "test.student@giki.edu.pk", "newpass123")

      # ------------------------------------------------------------ mobile
      step("mobile layout: messages list -> thread -> back")
      mctx = browser.new_context(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True)
      mp = mctx.new_page()
      watch(mp, "mobile")
      login(mp, "ajwa.aamir@giki.edu.pk")
      shot(mp, "09-mobile-home")
      mp.goto(BASE + "/messages.html")
      expect(mp.locator("#clist")).to_be_visible()
      mp.locator(".citem").first.click()
      expect(mp.locator("#clist")).to_be_hidden()
      expect(mp.locator("#msgin")).to_be_visible()
      shot(mp, "10-mobile-chat")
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
