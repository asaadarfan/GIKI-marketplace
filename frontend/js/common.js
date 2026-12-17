/* GIKI Marketplace — code shared by every page.
 *
 * Exposes one global, GIKI, with: the API client, HTML escaping and
 * formatting helpers, the nav bar, toasts, modals, the listing card, the
 * "save to watchlist" toggle, the review-a-seller form and the reviews popup.
 *
 * Every value that came from a user is passed through GIKI.esc() before it is
 * put into HTML.
 */
(function () {
  "use strict";

  var GIKI = (window.GIKI = {});
  GIKI.user = null;
  GIKI.meta = null;

  // ------------------------------------------------------------------ utils

  var ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  GIKI.esc = function (value) {
    if (value === null || value === undefined) return "";
    return String(value).replace(/[&<>"']/g, function (c) { return ESC[c]; });
  };
  var esc = GIKI.esc;

  GIKI.$ = function (id) { return document.getElementById(id); };
  var $ = GIKI.$;

  GIKI.price = function (n) { return "Rs. " + Number(n || 0).toLocaleString("en-PK"); };

  GIKI.timeAgo = function (iso) {
    if (!iso) return "";
    var then = new Date(iso), secs = Math.round((Date.now() - then.getTime()) / 1000);
    if (secs < 45) return "just now";
    var mins = Math.round(secs / 60);
    if (mins < 60) return mins + " min ago";
    var hrs = Math.round(mins / 60);
    if (hrs < 24) return hrs + " hr" + (hrs !== 1 ? "s" : "") + " ago";
    var days = Math.round(hrs / 24);
    if (days === 1) return "yesterday";
    if (days < 7) return days + " days ago";
    return GIKI.fmtDate(iso);
  };

  GIKI.fmtDate = function (iso) {
    if (!iso) return "";
    var d = new Date(iso), opts = { month: "short", day: "numeric" };
    if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
    return d.toLocaleDateString("en-PK", opts);
  };

  GIKI.fmtDateTime = function (iso) {
    if (!iso) return "";
    return new Date(iso).toLocaleString("en-PK", {
      weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
    });
  };

  GIKI.fmtChatTime = function (iso) {
    var d = new Date(iso), now = new Date();
    var time = d.toLocaleTimeString("en-PK", { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === now.toDateString()) return time;
    return GIKI.fmtDate(iso) + ", " + time;
  };

  GIKI.daysUntil = function (iso) {
    return Math.ceil((new Date(iso).getTime() - Date.now()) / 86400000);
  };

  GIKI.qs = function (name) { return new URLSearchParams(window.location.search).get(name); };

  /** "CS · Year 3"; empty for a deleted account, which has neither. */
  GIKI.deptYear = function (u) {
    return [u.dept, u.year ? "Year " + u.year : ""].filter(Boolean).join(" · ");
  };

  /** A calendar day from the API ("2026-12-18"), which must not shift with the time zone. */
  GIKI.fmtDay = function (day) {
    var p = String(day).split("-").map(Number);
    return new Date(p[0], p[1] - 1, p[2]).toLocaleDateString("en-PK", { weekday: "short", month: "short", day: "numeric" });
  };
  GIKI.pickupText = function (sale) {
    return sale.pickup_start === sale.pickup_end ? GIKI.fmtDay(sale.pickup_start) :
      GIKI.fmtDay(sale.pickup_start) + " to " + GIKI.fmtDay(sale.pickup_end);
  };

  /** The tip shown on every listing and at the top of every chat. */
  GIKI.safetyTip = function () {
    return '<div class="safety"><span aria-hidden="true">&#128737;</span><span><strong>Meet in a public place on campus</strong>, such as ' +
      esc(GIKI.meta.meeting_points.join(", ")) + '. Check the item before you pay. ' +
      '<a href="help.html">Safety tips</a></span></div>';
  };

  GIKI.pal = function (id) { return ["#F3EFE9", "#E8F0FE", "#FEF3C7", "#F0FDF4", "#FDF2F8"][Math.abs(id || 0) % 5]; };

  GIKI.condBadge = function (c) {
    var m = { "Brand New": "bn", "Like New": "bn", "Good": "bg", "Fair": "bf", "Used": "bu" };
    return '<span class="bdg ' + (m[c] || "bu") + '">' + esc(c) + "</span>";
  };

  GIKI.stars = function (avg) {
    if (avg === null || avg === undefined) {
      return '<span style="font-size:.73rem;color:var(--tx3)">No reviews</span>';
    }
    var h = "";
    for (var i = 1; i <= 5; i++) h += i <= Math.round(avg) ? "⭐" : "☆";
    return '<span style="font-size:.79rem">' + h + '</span><span style="font-size:.73rem;color:var(--tx3)"> ' +
      Number(avg).toFixed(1) + "</span>";
  };

  GIKI.starRow = function (n) {
    var s = "";
    for (var i = 1; i <= 5; i++) s += i <= n ? "⭐" : "☆";
    return s;
  };

  GIKI.debounce = function (fn, ms) {
    var t;
    return function () {
      var args = arguments, self = this;
      clearTimeout(t);
      t = setTimeout(function () { fn.apply(self, args); }, ms);
    };
  };

  // ------------------------------------------------------------------ API client

  function ApiError(status, message, data) {
    this.status = status;
    this.message = message;
    this.data = data || {};
    this.fields = this.data.fields || {};
    this.redirecting = false;
  }
  ApiError.prototype = Object.create(Error.prototype);
  GIKI.ApiError = ApiError;

  GIKI.loginUrl = function () {
    var next = window.location.pathname + window.location.search;
    return "login.html" + (next && next !== "/" && next.indexOf("login.html") === -1 ? "?next=" + encodeURIComponent(next) : "");
  };

  /** GIKI.api("GET", "/listings?q=x") / GIKI.api("POST", "/x", {json}) / (... , formData) */
  GIKI.api = async function (method, path, body, opts) {
    opts = opts || {};
    var init = {
      method: method,
      credentials: "same-origin",
      headers: { "X-Requested-With": "fetch", "Accept": "application/json" },
    };
    if (body instanceof FormData) {
      init.body = body;
    } else if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    var res;
    try {
      res = await fetch("/api" + path, init);
    } catch (e) {
      throw new ApiError(0, "Network error — check your connection and try again.");
    }
    var data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      var err = new ApiError(res.status, (data && data.error) || "Request failed (" + res.status + ").", data);
      if (res.status === 401 && !opts.allow401) {
        err.redirecting = true;
        window.location.href = GIKI.loginUrl();
      }
      throw err;
    }
    return data || {};
  };

  /** Show an API error as a toast (ignored while redirecting to sign-in). */
  GIKI.fail = function (err) {
    if (err && err.redirecting) return;
    if (!(err instanceof ApiError)) console.error(err);
    GIKI.toast((err && err.message) || "Something went wrong.", "er", 4500);
  };

  /** Put server field errors under the matching inputs. map: {field: [inputId, errorElId]} */
  GIKI.fieldErrors = function (err, map) {
    var shown = false;
    Object.keys(map).forEach(function (field) {
      var ids = map[field], input = $(ids[0]), box = $(ids[1]);
      var msg = err && err.fields && err.fields[field];
      if (input) input.classList.toggle("err", !!msg);
      if (box) {
        box.textContent = msg || "";
        box.classList.toggle("show", !!msg);
      }
      if (msg) shown = true;
    });
    return shown;
  };

  GIKI.setBusy = function (btn, busy, label) {
    if (!btn) return;
    if (busy) {
      btn.dataset.label = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<span class="spin" style="width:14px;height:14px;border-width:2px;"></span> ' + esc(label || "Working…");
    } else {
      btn.disabled = false;
      if (btn.dataset.label) btn.innerHTML = btn.dataset.label;
    }
  };

  // ------------------------------------------------------------------ toasts & modals

  GIKI.toast = function (msg, type, dur) {
    dur = dur || 3000;
    var c = $("tc");
    if (!c) {
      c = document.createElement("div");
      c.id = "tc";
      c.className = "tc";
      c.setAttribute("role", "status");
      document.body.appendChild(c);
    }
    var icons = { ok: "✓", er: "✗", wn: "!" };
    var t = document.createElement("div");
    t.className = "tos" + (type ? " " + type : "");
    var ic = document.createElement("span");
    ic.textContent = icons[type] || "i";
    var tx = document.createElement("span");
    tx.textContent = msg;
    t.appendChild(ic);
    t.appendChild(tx);
    c.appendChild(t);
    requestAnimationFrame(function () { t.classList.add("show"); });
    setTimeout(function () {
      t.classList.remove("show");
      setTimeout(function () { t.remove(); }, 280);
    }, dur);
  };
  window.showToast = GIKI.toast;

  GIKI.openMdl = function (id) {
    var e = $(id);
    if (!e) return;
    e.classList.add("open");
    var first = e.querySelector("input:not([type=hidden]),select,textarea");
    if (first) setTimeout(function () { first.focus(); }, 60);
  };
  GIKI.closeMdl = function (id) { var e = $(id); if (e) e.classList.remove("open"); };
  window.openMdl = GIKI.openMdl;
  window.closeMdl = GIKI.closeMdl;

  /** Promise-based confirm dialog using the app's modal style. */
  GIKI.confirm = function (title, text, okLabel, danger) {
    return new Promise(function (resolve) {
      var m = $("confirm-mdl");
      $("cf-title").textContent = title;
      $("cf-text").textContent = text || "";
      var ok = $("cf-ok");
      ok.textContent = okLabel || "Confirm";
      ok.className = "btn " + (danger ? "btn-er" : "btn-pr");
      function done(v) {
        m.classList.remove("open");
        ok.onclick = null;
        $("cf-cancel").onclick = null;
        m._resolve = null;
        resolve(v);
      }
      m._resolve = done;
      ok.onclick = function () { done(true); };
      $("cf-cancel").onclick = function () { done(false); };
      m.classList.add("open");
      setTimeout(function () { ok.focus(); }, 60);
    });
  };

  document.addEventListener("click", function (e) {
    if (e.target.classList && e.target.classList.contains("mov")) {
      if (e.target._resolve) e.target._resolve(false);
      else e.target.classList.remove("open");
    }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    document.querySelectorAll(".mov.open").forEach(function (m) {
      if (m._resolve) m._resolve(false);
      else m.classList.remove("open");
    });
  });

  // ------------------------------------------------------------------ shared markup

  var FOOT = '<strong>GIKI Marketplace</strong> &nbsp;|&nbsp; CS272 HCI &nbsp;|&nbsp; ' +
    'Ajwa Aamir &middot; Asaad Arfan &middot; Asfar Javed &middot; Yousaf Rehman' +
    '<div class="foot-links"><a href="help.html">Help &amp; Safety</a><a href="rules.html">Rules &amp; Privacy</a></div>';

  function navHtml() {
    return '' +
      '<a href="index.html" class="nav-brand"><img src="images/logo.png" class="nav-logo" alt="GIKI Logo"><span>GIKI Marketplace</span></a>' +
      '<a href="index.html" class="nav-lnk" style="font-size:1.1rem;padding:.36rem .52rem;flex-shrink:0;" title="Home" aria-label="Home">&#127968;</a>' +
      '<div class="nav-srch"><span class="srch-ic">&#128269;</span>' +
      '<input type="search" id="navq" placeholder="Search listings&#8230;" autocomplete="off" aria-label="Search listings" maxlength="100"></div>' +
      '<div class="nav-acts">' +
      '<a href="messages.html" class="nav-lnk" id="msgnav">Messages<span id="msgbdg" style="display:none;background:var(--er);color:#fff;border-radius:10px;font-size:.65rem;font-weight:700;padding:.05rem .35rem;margin-left:.28rem;vertical-align:middle;line-height:1.2;"></span></a>' +
      '<a href="#" class="nav-lnk hide-sm" id="navrev">&#9998; Review</a>' +
      '<a href="create-listing.html" class="nav-sell">+ Sell</a>' +
      '<div class="av-wrap" id="avwrap">' +
      '<button class="av-btn" id="avbtn" aria-haspopup="true" aria-label="Account menu">?</button>' +
      '<div class="av-menu" id="avmenu">' +
      '<div class="av-mhd"><div class="nm" id="avnm">&nbsp;</div><div class="dp" id="avdp">&nbsp;</div></div>' +
      '<a href="profile.html">&#128100; Profile</a>' +
      '<a href="profile.html#listings">&#128203; My Listings</a>' +
      '<a href="profile.html#saved">&#9825; Saved Items</a>' +
      '<a href="clear-outs.html">&#129529; Clear-out Sales</a>' +
      '<a href="wanted.html">&#128270; Wanted Posts</a>' +
      '<a href="settings.html">&#9881; Account Settings</a>' +
      '<a href="help.html">&#10067; Help &amp; Safety</a>' +
      '<a href="admin.html" id="avadmin" hidden></a>' +
      '<div class="av-sep"></div>' +
      '<button id="avout" class="av-dng">&#128682; Sign Out</button>' +
      "</div></div></div>";
  }

  // Help and rules can be read before signing in.
  function guestNavHtml() {
    return '<a href="index.html" class="nav-brand"><img src="images/logo.png" class="nav-logo" alt="GIKI Logo"><span>GIKI Marketplace</span></a>' +
      '<div class="nav-acts"><a href="login.html" class="nav-sell">Sign In</a></div>';
  }

  function sharedModalsHtml(meta) {
    var sat = (meta.satisfaction || []).map(function (s) {
      return '<option value="' + esc(s) + '">' + esc(s) + "</option>";
    }).join("");
    var starSpans = [1, 2, 3, 4, 5].map(function (v) {
      return '<span class="rv-star" data-v="' + v + '" role="button" tabindex="0" aria-label="' + v + ' star' + (v > 1 ? "s" : "") + '">&#9733;</span>';
    }).join("");
    return '' +
      // Review a seller
      '<div class="mov" id="rev-mdl"><div class="mdl" style="max-width:445px;">' +
      '<div class="mhd"><h3>&#9998; Review a Seller</h3><button class="mx" data-close="rev-mdl" aria-label="Close">&#10005;</button></div>' +
      '<div class="mbd">' +
      '<p class="hint" style="margin:-.2rem 0 .8rem;">You can review sellers you have messaged about an item.</p>' +
      '<div class="fgrp" id="rv-seller-fixed" hidden><label class="flbl">Seller</label><div id="rv-seller-name" style="font-weight:600;font-size:.9rem;"></div></div>' +
      '<div class="fgrp" id="rv-seller-wrap"><label class="flbl" for="rv-seller">Seller email <span style="color:var(--er)">*</span></label><input type="email" id="rv-seller" class="fc" placeholder="seller@giki.edu.pk" autocomplete="off"><div class="ferr" id="rv-seller-e"></div></div>' +
      '<div class="fgrp"><label class="flbl" for="rv-prod">What did you buy? <span style="color:var(--er)">*</span></label><input type="text" id="rv-prod" class="fc" placeholder="e.g. Calculus Textbook" maxlength="80"><div class="ferr" id="rv-prod-e"></div></div>' +
      '<div class="fgrp"><label class="flbl">Star rating <span style="color:var(--er)">*</span></label><div id="rv-stars" style="display:flex;gap:.28rem;margin-top:.18rem;">' + starSpans + '</div><div class="ferr" id="rv-stars-e"></div></div>' +
      '<div class="fgrp"><label class="flbl" for="rv-sat">Overall satisfaction</label><select id="rv-sat" class="fc"><option value="">Select&hellip;</option>' + sat + "</select></div>" +
      '<div class="fgrp"><label class="flbl" for="rv-txt">Comments (optional)</label><textarea id="rv-txt" class="fc" maxlength="1000" placeholder="Share your experience with this seller&#8230;"></textarea></div>' +
      "</div>" +
      '<div class="mft"><button class="btn btn-gh" data-close="rev-mdl">Cancel</button><button class="btn btn-pr" id="rv-submit">Submit Review</button></div>' +
      "</div></div>" +
      // Reviews popup
      '<div class="mov" id="revp-mdl"><div class="mdl" style="max-width:500px;">' +
      '<div class="mhd"><div><h3 id="revp-title" style="margin-bottom:.18rem;">Reviews</h3><div id="revp-meta" style="font-size:.78rem;color:var(--tx3);"></div></div>' +
      '<button class="mx" data-close="revp-mdl" aria-label="Close">&#10005;</button></div>' +
      '<div class="mbd" id="revp-body" style="max-height:55vh;overflow-y:auto;padding-top:.4rem;"></div>' +
      '<div class="mft" style="justify-content:space-between;"><a class="btn btn-gh btn-sm" id="revp-profile" href="#">View seller profile</a><button class="btn btn-gh btn-sm" data-close="revp-mdl">Close</button></div>' +
      "</div></div>" +
      // Report a listing or a user
      '<div class="mov" id="rep-mdl"><div class="mdl">' +
      '<div class="mhd"><h3 id="rep-title">Report</h3><button class="mx" data-close="rep-mdl" aria-label="Close">&#10005;</button></div>' +
      '<div class="mbd"><div class="fg"><label class="lbl" for="rep-reason">Reason</label><select class="fc" id="rep-reason"></select></div>' +
      '<div class="fg"><label class="lbl" for="rep-details">Details (optional)</label>' +
      '<textarea class="fc" id="rep-details" rows="2" maxlength="1000" placeholder="Describe the issue&hellip;"></textarea></div>' +
      '<p class="hint">Reports are reviewed by the marketplace moderators. The other person won\'t see who reported.</p></div>' +
      '<div class="mft"><button class="btn btn-gh" data-close="rep-mdl">Cancel</button><button class="btn btn-er" id="rep-submit">Submit</button></div>' +
      "</div></div>" +
      // Confirm dialog
      '<div class="mov" id="confirm-mdl"><div class="mdl" style="max-width:400px;">' +
      '<div class="mhd"><h3 id="cf-title">Are you sure?</h3></div>' +
      '<div class="mbd"><p id="cf-text" style="font-size:.86rem;color:var(--tx2);"></p></div>' +
      '<div class="mft"><button class="btn btn-gh" id="cf-cancel">Cancel</button><button class="btn btn-pr" id="cf-ok">Confirm</button></div>' +
      "</div></div>" +
      '<div id="tc" class="tc" role="status" aria-live="polite"></div>';
  }

  document.addEventListener("click", function (e) {
    var closer = e.target.closest && e.target.closest("[data-close]");
    if (closer) {
      e.preventDefault();
      GIKI.closeMdl(closer.getAttribute("data-close"));
    }
  });

  // ------------------------------------------------------------------ nav

  function fillNav(user) {
    $("avbtn").textContent = user.initials;
    $("avnm").textContent = user.name;
    var role = { admin: "Admin", moderator: "Moderator" }[user.role];
    $("avdp").textContent = GIKI.deptYear(user) + (role ? " · " + role : "");
    $("avadmin").hidden = !role;
    $("avadmin").textContent = user.role === "admin" ? "🛡 Admin Dashboard" : "🛡 Moderation";
  }
  GIKI.fillNav = fillNav;

  function wireNav() {
    var menu = $("avmenu");
    $("avbtn").addEventListener("click", function (e) {
      e.stopPropagation();
      menu.style.display = menu.style.display === "block" ? "none" : "block";
    });
    document.addEventListener("click", function (e) {
      if (!$("avwrap").contains(e.target)) menu.style.display = "none";
    });
    $("avout").addEventListener("click", GIKI.logout);
    $("navrev").addEventListener("click", function (e) {
      e.preventDefault();
      GIKI.openReviewModal({});
    });
    // Outside the home page, searching jumps to the home page with the query.
    var q = $("navq");
    if (!document.body.hasAttribute("data-home")) {
      q.addEventListener("keydown", function (e) {
        if (e.key === "Enter" && q.value.trim()) {
          window.location.href = "index.html?q=" + encodeURIComponent(q.value.trim());
        }
      });
    }
  }

  GIKI.logout = async function () {
    try { await GIKI.api("POST", "/auth/logout", {}, { allow401: true }); } catch (e) { /* signed out anyway */ }
    window.location.href = "login.html";
  };

  GIKI.refreshUnread = async function () {
    try {
      var r = await GIKI.api("GET", "/me/unread");
      var b = $("msgbdg");
      if (b) {
        b.textContent = r.conversations || "";
        b.style.display = r.conversations ? "inline" : "none";
      }
      return r.conversations;
    } catch (e) {
      return null;
    }
  };

  /**
   * Start a page: render the nav, load the signed-in user and the vocabularies.
   * Redirects to the sign-in page when there is no session, unless opts.guests is set:
   * then GIKI.user is null for visitors who aren't signed in.
   */
  GIKI.boot = async function (opts) {
    opts = opts || {};
    var nav = $("nav");
    if (nav) {
      nav.innerHTML = navHtml();
      wireNav();
      if (opts.active) {
        var a = nav.querySelector('a[href="' + opts.active + '"]');
        if (a) a.classList.add("on");
      }
    }
    var foot = $("foot");
    if (foot) foot.innerHTML = FOOT;
    var results = await Promise.all([
      GIKI.api("GET", "/auth/me", undefined, { allow401: opts.guests }).catch(function (err) {
        if (opts.guests && err.status === 401) return { user: null };
        throw err;
      }),
      GIKI.api("GET", "/meta"),
    ]);
    GIKI.user = results[0].user;
    GIKI.meta = results[1];
    if (!GIKI.user) {
      if (nav) nav.innerHTML = guestNavHtml();
      return null;
    }
    document.body.insertAdjacentHTML("beforeend", sharedModalsHtml(GIKI.meta));
    wireReviewModal();
    if (nav) {
      fillNav(GIKI.user);
      GIKI.refreshUnread();
      setInterval(function () { if (!document.hidden) GIKI.refreshUnread(); }, 30000);
      document.addEventListener("visibilitychange", function () { if (!document.hidden) GIKI.refreshUnread(); });
    }
    return GIKI.user;
  };

  // ------------------------------------------------------------------ listing card

  /**
   * opts.actions(listing) -> extra HTML (buttons) shown under the card.
   * opts.saveButton (default true) -> show the heart on listings you don't own.
   */
  GIKI.listingCard = function (l, opts) {
    opts = opts || {};
    var img = l.image ? '<img src="' + esc(l.image) + '" alt="' + esc(l.title) + '" loading="lazy" onerror="this.remove()">' : "";
    var overlay = "";
    if (l.state === "sold") overlay = '<div class="sold-ov">SOLD</div>';
    else if (l.state === "expired") overlay = '<div class="state-ov">EXPIRED</div>';
    else if (l.state === "reserved") overlay = '<div class="res-tag">RESERVED</div>';
    else if (l.state === "removed") overlay = '<div class="state-ov removed">REMOVED</div>';
    var save = "";
    if (!l.is_owner && opts.saveButton !== false) {
      save = '<button class="savbtn' + (l.is_saved ? " saved" : "") + '" data-save="' + l.id + '" aria-pressed="' +
        (l.is_saved ? "true" : "false") + '" title="' + (l.is_saved ? "Remove from saved" : "Save") + '">' +
        (l.is_saved ? "&#9829;" : "&#9825;") + "</button>";
    }
    var r = l.seller.rating;
    var spot = (l.spots && l.spots[0]) ? "&#128205; " + esc(l.spots[0]) : "";
    var acts = opts.actions ? '<div class="card-acts">' + opts.actions(l) + "</div>" : "";
    return '<div class="card lc" data-href="listing-detail.html?id=' + l.id + '" tabindex="0" role="link" aria-label="' + esc(l.title) + '">' +
      '<div class="ci" style="background:' + GIKI.pal(l.id) + '">' + img + '<span class="fb">' + esc(l.icon) + "</span>" +
      '<span class="cbdg">' + GIKI.condBadge(l.condition) + "</span>" + save + overlay + "</div>" +
      '<div class="cb">' +
      '<div class="ct" title="' + esc(l.title) + '">' + esc(l.title) + "</div>" +
      '<div class="cp">' + GIKI.price(l.price) + "</div>" +
      '<div class="cm"><span>' + spot + "</span>" +
      '<span class="rating-btn" data-reviews="' + l.seller.id + '" data-name="' + esc(l.seller.name) + '" title="View seller reviews">' +
      GIKI.stars(r.avg) + (r.count ? '<span style="font-size:.68rem;color:var(--tx3);"> (' + r.count + ")</span>" : "") + "</span></div>" +
      (l.clear_out ? '<div class="cm"><a class="co-chip" href="clear-outs.html?id=' + l.clear_out.id + '" title="Clear-out sale">&#129529; ' + esc(l.clear_out.tag) + "</a></div>" : "") +
      '<div class="cm"><span style="background:var(--sf2);padding:1px 7px;border-radius:10px;">' + esc(l.seller.dept) +
      " &middot; Yr " + esc(l.seller.year) + '</span><span style="margin-left:auto;">' + esc(GIKI.timeAgo(l.created_at)) + "</span></div>" +
      acts + "</div></div>";
  };

  GIKI.emptyState = function (icon, title, text) {
    return '<div class="empty"><div class="ei">' + icon + "</div><h4>" + esc(title) + "</h4><p>" + text + "</p></div>";
  };

  // Card clicks, keyboard activation, hearts and rating links (event delegation).
  document.addEventListener("click", function (e) {
    var t = e.target;
    if (!t.closest) return;
    var saveBtn = t.closest("[data-save]");
    if (saveBtn) {
      e.preventDefault();
      e.stopPropagation();
      GIKI.toggleSave(Number(saveBtn.getAttribute("data-save")));
      return;
    }
    var rev = t.closest("[data-reviews]");
    if (rev) {
      e.preventDefault();
      e.stopPropagation();
      GIKI.openReviewsPopup(Number(rev.getAttribute("data-reviews")), rev.getAttribute("data-name"));
      return;
    }
    if (t.closest("button, a, input, select, textarea, label")) return;
    var card = t.closest("[data-href]");
    if (card) window.location.href = card.getAttribute("data-href");
  });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter") return;
    var t = e.target;
    if (t && t.hasAttribute && t.hasAttribute("data-href")) window.location.href = t.getAttribute("data-href");
  });

  GIKI.toggleSave = async function (id) {
    var btns = document.querySelectorAll('[data-save="' + id + '"]');
    var saved = btns.length ? btns[0].classList.contains("saved") : false;
    try {
      await GIKI.api(saved ? "DELETE" : "POST", "/listings/" + id + "/save");
      saved = !saved;
      btns.forEach(function (b) {
        b.classList.toggle("saved", saved);
        b.setAttribute("aria-pressed", saved ? "true" : "false");
        b.title = saved ? "Remove from saved" : "Save";
        if (b.classList.contains("savbtn")) b.innerHTML = saved ? "&#9829;" : "&#9825;";
      });
      GIKI.toast(saved ? "Saved to watchlist" : "Removed from watchlist", saved ? "ok" : undefined);
      document.dispatchEvent(new CustomEvent("giki:saved", { detail: { id: id, saved: saved } }));
    } catch (err) {
      GIKI.fail(err);
    }
  };

  // ------------------------------------------------------------------ reports

  /** Open the report dialog for `path` ("/listings/7" or "/users/3"). onDone runs once it's reported. */
  GIKI.openReport = function (title, path, reasons, onDone) {
    $("rep-title").textContent = title;
    $("rep-reason").innerHTML = reasons.map(function (x) {
      return '<option value="' + esc(x) + '">' + esc(x) + "</option>";
    }).join("");
    $("rep-details").value = "";
    $("rep-submit").onclick = async function () {
      var btn = this;
      GIKI.setBusy(btn, true, "Submitting…");
      try {
        var r = await GIKI.api("POST", path + "/report", { reason: $("rep-reason").value, details: $("rep-details").value.trim() });
        GIKI.closeMdl("rep-mdl");
        GIKI.toast("Report submitted (" + r.reference + "). Thanks for keeping the marketplace safe.", "ok", 5000);
        onDone();
      } catch (err) {
        GIKI.fail(err);
        if (err.status === 409) { GIKI.closeMdl("rep-mdl"); onDone(); }
      } finally {
        GIKI.setBusy(btn, false);
      }
    };
    GIKI.openMdl("rep-mdl");
  };

  // ------------------------------------------------------------------ reviews

  var rvStars = 0, rvContext = {};

  function paintStars(n) {
    document.querySelectorAll("#rev-mdl .rv-star").forEach(function (s, i) {
      s.style.color = i < n ? "var(--ac)" : "var(--bd)";
    });
  }

  function wireReviewModal() {
    var stars = document.querySelectorAll("#rev-mdl .rv-star");
    stars.forEach(function (s) {
      var v = Number(s.getAttribute("data-v"));
      s.addEventListener("mouseover", function () { paintStars(v); });
      s.addEventListener("click", function () { rvStars = v; paintStars(v); });
      s.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); rvStars = v; paintStars(v); }
      });
    });
    $("rv-stars").addEventListener("mouseleave", function () { paintStars(rvStars); });
    $("rv-submit").addEventListener("click", submitReview);
  }

  /** ctx: {sellerEmail | sellerId+sellerName, product, listingId} — any of them may be missing. */
  GIKI.openReviewModal = function (ctx) {
    rvContext = ctx || {};
    rvStars = 0;
    var fixed = !!rvContext.sellerId;
    $("rv-seller-fixed").hidden = !fixed;
    $("rv-seller-wrap").hidden = fixed;
    $("rv-seller-name").textContent = rvContext.sellerName || "";
    $("rv-seller").value = rvContext.sellerEmail || "";
    $("rv-prod").value = rvContext.product || "";
    $("rv-txt").value = "";
    $("rv-sat").value = "";
    GIKI.fieldErrors(null, { seller_email: ["rv-seller", "rv-seller-e"], product: ["rv-prod", "rv-prod-e"], stars: [null, "rv-stars-e"] });
    paintStars(0);
    GIKI.openMdl("rev-mdl");
    if (rvContext.sellerEmail || fixed) setTimeout(function () { (rvContext.product ? $("rv-stars").querySelector(".rv-star") : $("rv-prod")).focus(); }, 80);
  };
  window.openRevModal = function () { GIKI.openReviewModal({}); };

  async function submitReview() {
    var body = {
      seller_email: $("rv-seller").value.trim(),
      product: $("rv-prod").value.trim(),
      stars: rvStars,
      satisfaction: $("rv-sat").value,
      comment: $("rv-txt").value.trim(),
    };
    if (rvContext.sellerId) {
      delete body.seller_email;
      body.seller_id = rvContext.sellerId;
    }
    var local = {};
    if (!rvContext.sellerId && !body.seller_email) local.seller_email = "Please enter seller email.";
    if (!body.product) local.product = "Please enter what you bought.";
    if (!rvStars) local.stars = "Please select a star rating.";
    var map = { seller_email: ["rv-seller", "rv-seller-e"], product: ["rv-prod", "rv-prod-e"], stars: [null, "rv-stars-e"] };
    if (Object.keys(local).length) {
      GIKI.fieldErrors({ fields: local }, map);
      return;
    }
    if (rvContext.listingId && rvContext.sellerEmail && body.seller_email &&
        body.seller_email.toLowerCase() === rvContext.sellerEmail.toLowerCase()) {
      body.listing_id = rvContext.listingId;
    }
    var btn = $("rv-submit");
    GIKI.setBusy(btn, true, "Submitting…");
    try {
      var r = await GIKI.api("POST", "/reviews", body);
      GIKI.closeMdl("rev-mdl");
      GIKI.toast(r.updated ? "Your review of " + r.seller.name + " was updated" : "Review submitted!", "ok");
      document.dispatchEvent(new CustomEvent("giki:reviewed", { detail: r }));
    } catch (err) {
      if (!GIKI.fieldErrors(err, map) || err.status === 403) GIKI.fail(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  }

  GIKI.reviewHtml = function (r, opts) {
    opts = opts || {};
    var ini = (r.from || "?").split(/\s+/).filter(Boolean).map(function (p) { return p[0]; }).join("").slice(0, 2).toUpperCase();
    var del = opts.deletable && r.is_mine ?
      '<button class="btn btn-gh btn-sm" data-del-review="' + r.id + '" style="font-size:.68rem;padding:1px 7px;margin-left:.3rem;">Delete</button>' : "";
    return '<div style="display:flex;gap:.68rem;padding:.75rem 0;border-bottom:1px solid var(--bd);">' +
      '<div class="sav" style="font-size:.82rem;flex-shrink:0;">' + esc(ini) + "</div>" +
      '<div style="flex:1;min-width:0;">' +
      '<div style="display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;">' +
      '<span style="font-weight:600;font-size:.86rem;">' + esc(r.from) + "</span>" +
      '<span style="font-size:.72rem;color:var(--tx3);">' + esc(r.dept) + "</span>" +
      (r.satisfaction ? '<span style="font-size:.71rem;color:var(--tx3);background:var(--sf2);padding:1px 6px;border-radius:8px;">' + esc(r.satisfaction) + "</span>" : "") +
      '<span style="font-size:.82rem;">' + GIKI.starRow(r.stars) + "</span>" +
      '<span style="font-size:.72rem;color:var(--tx3);margin-left:auto;">' + esc(GIKI.fmtDate(r.created_at)) + del + "</span>" +
      "</div>" +
      (r.product ? '<div style="font-size:.74rem;color:var(--tx3);margin-top:.1rem;">Re: ' + esc(r.product) + "</div>" : "") +
      (r.comment ? '<p style="font-size:.82rem;color:var(--tx2);margin-top:.22rem;white-space:pre-wrap;">' + esc(r.comment) + "</p>" : "") +
      "</div></div>";
  };

  GIKI.openReviewsPopup = async function (sellerId, sellerName) {
    $("revp-title").textContent = (sellerName || "Seller") + " — Reviews";
    $("revp-meta").textContent = "Loading…";
    $("revp-body").innerHTML = '<p style="text-align:center;padding:2rem;"><span class="spin"></span></p>';
    $("revp-profile").href = "profile.html?id=" + encodeURIComponent(sellerId);
    GIKI.openMdl("revp-mdl");
    try {
      var r = await GIKI.api("GET", "/users/" + sellerId + "/reviews");
      $("revp-meta").textContent = r.rating.count ?
        "⭐ " + r.rating.avg.toFixed(1) + " · " + r.rating.count + " review" + (r.rating.count !== 1 ? "s" : "") : "No reviews yet";
      $("revp-body").innerHTML = r.reviews.length ? r.reviews.map(function (x) { return GIKI.reviewHtml(x); }).join("") :
        '<p style="text-align:center;padding:2rem;color:var(--tx3);">No reviews yet.</p>';
    } catch (err) {
      $("revp-meta").textContent = "";
      $("revp-body").innerHTML = '<p style="text-align:center;padding:2rem;color:var(--er);">' + esc(err.message) + "</p>";
    }
  };
  window.openRevPopup = GIKI.openReviewsPopup;

  /** Render a spot picker (multi or single select) into `el`. */
  GIKI.spotOption = function (spot, selected) {
    return '<div class="spop' + (selected ? " sel" : "") + '" data-spot="' + esc(spot) + '" role="button" tabindex="0" aria-pressed="' +
      (selected ? "true" : "false") + '">&#128205; ' + esc(spot) + ' <span class="spck">&#10003;</span></div>';
  };

  /** Turn a canvas-compressed data URL into a Blob for upload. */
  GIKI.dataUrlToBlob = function (dataUrl) {
    var parts = dataUrl.split(","), mime = parts[0].match(/:(.*?);/)[1];
    var bin = atob(parts[1]), arr = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    return new Blob([arr], { type: mime });
  };
})();
