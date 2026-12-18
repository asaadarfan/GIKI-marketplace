/* Profile: your own (listings you manage, saved items, ratings received) or
 * another student's public profile (profile.html?id=N). */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var profile = null, isMe = true;
  var myListings = [], savedListings = [];

  function swTab(name) {
    if (!isMe && name === "saved") name = "listings";
    ["listings", "saved", "ratings"].forEach(function (t) {
      $("tab-" + t).classList.toggle("on", t === name);
      $("tab-" + t).setAttribute("aria-selected", t === name ? "true" : "false");
      $("p-" + t).classList.toggle("on", t === name);
    });
  }

  function renderHeader() {
    var u = profile;
    document.title = (isMe ? "My Profile" : u.name) + " — GIKI Marketplace";
    $("profav").textContent = u.initials;
    $("profnm").textContent = u.name + (isMe ? " (you)" : "");
    $("profadmin").hidden = u.role === "user";
    $("profadmin").textContent = u.role === "admin" ? "Admin" : "Moderator";
    $("profdept").textContent = GIKI.deptYear(u);
    $("profphone").hidden = !u.phone;
    $("profphone").innerHTML = u.phone ? '&#128222; <a href="tel:' + esc(u.phone) + '">' + esc(u.phone) + "</a>" +
      (isMe ? ' <span style="opacity:.75;font-size:.76rem;">(visible to other students)</span>' : "") : "";
    $("profbio").textContent = u.bio || "";
    $("mylistcnt").textContent = u.active_listings;
    $("soldcnt").textContent = u.sold_count;
    $("rateval").textContent = u.rating.avg !== null ? "⭐ " + u.rating.avg.toFixed(1) : "—";
    $("sincev").textContent = new Date(u.created_at).toLocaleDateString("en-PK", { month: "short", year: "numeric" });
    if (isMe) {
      $("profacts").innerHTML = '<a href="settings.html" class="btn btn-sm" style="background:rgba(255,255,255,.15);color:#fff;border-color:rgba(255,255,255,.35);">&#9881; Edit Profile</a>';
    } else {
      $("profacts").innerHTML = '<button class="btn btn-sm" id="repthis"' + (u.has_reported ? " disabled" : "") + ' style="background:rgba(255,255,255,.15);color:#fff;border-color:rgba(255,255,255,.35);">&#128681; ' + (u.has_reported ? "Reported" : "Report") + "</button>";
      $("repthis").addEventListener("click", function () {
        GIKI.openReport("Report " + u.name, "/users/" + u.id, GIKI.meta.user_report_reasons, function () {
          profile.has_reported = true;
          renderHeader();
        });
      });
    }
  }

  // ---------------------------------------------------------------- listings

  function renderListings() {
    var filter = $("lfilter").value;
    var items = isMe && filter !== "all" ? myListings.filter(function (l) { return l.state === filter; }) : myListings;
    var n = myListings.length;
    $("mylistlbl").textContent = isMe ?
      n + " listing" + (n !== 1 ? "s" : "") + " in total" :
      n + " listing" + (n !== 1 ? "s" : "");
    var g = $("mygrid");
    if (!items.length) {
      g.innerHTML = isMe ?
        (n ? GIKI.emptyState("&#128230;", "Nothing here", "No listings match this filter.") :
          GIKI.emptyState("&#128230;", "No listings yet", "Click <strong>+ New Listing</strong> to list your first item.")) :
        GIKI.emptyState("&#128230;", "No listings", esc(profile.name) + " has nothing for sale right now.");
      return;
    }
    g.innerHTML = items.map(function (l) {
      return GIKI.listingCard(l, isMe ? { actions: GIKI.ownerButtons } : {});
    }).join("");
  }

  async function loadListings() {
    try {
      var r = await GIKI.api("GET", "/users/" + profile.id + "/listings");
      myListings = r.listings;
      renderListings();
    } catch (err) {
      $("mygrid").innerHTML = GIKI.emptyState("&#9888;", "Couldn't load listings", esc(err.message));
    }
  }

  async function refreshStats() {
    try {
      var r = await GIKI.api("GET", "/users/" + profile.id);
      profile = r.user;
      renderHeader();
    } catch (err) { /* header keeps old numbers */ }
  }

  // ---------------------------------------------------------------- saved

  function renderSaved() {
    var g = $("savedgrid");
    if (!savedListings.length) {
      g.innerHTML = GIKI.emptyState("&#9825;", "No saved items", "Tap the heart on any listing to save it here.");
      $("savedlbl").textContent = "";
      return;
    }
    // Sold, expired and hidden listings stay on the list, marked, until the student removes them (FR-47).
    g.innerHTML = savedListings.map(function (l) {
      if (l.state !== "unavailable") return GIKI.listingCard(l);
      return '<div class="card lc gone"><div class="ci" style="background:var(--sf2)"><span class="fb">' + esc(l.icon) + "</span>" +
        '<div class="state-ov removed">UNAVAILABLE</div></div><div class="cb"><div class="ct" title="' + esc(l.title) + '">' + esc(l.title) +
        '</div><p class="hint" style="margin:.2rem 0 .5rem;">This listing is no longer available.</p>' +
        '<button class="btn btn-gh btn-sm saved" data-save="' + l.id + '">Remove from saved</button></div></div>';
    }).join("");
    var gone = savedListings.filter(function (l) { return !l.available; }).length;
    $("savedlbl").textContent = savedListings.length + " saved" + (gone ? " · " + gone + " no longer available" : "");
  }

  async function loadSaved() {
    try {
      var r = await GIKI.api("GET", "/me/saved");
      savedListings = r.listings;
      renderSaved();
    } catch (err) {
      $("savedgrid").innerHTML = GIKI.emptyState("&#9888;", "Couldn't load saved items", esc(err.message));
    }
  }

  // ---------------------------------------------------------------- ratings (FR-45)

  async function loadRatings() {
    try {
      var r = await GIKI.api("GET", "/users/" + profile.id + "/ratings");
      $("revlbl").textContent = (isMe ? "Ratings you have received: " : "") + GIKI.ratingSummary(r.rating);
      $("revlist").innerHTML = r.ratings.length ? r.ratings.map(GIKI.ratingHtml).join("") :
        '<div style="text-align:center;padding:2.5rem;color:var(--tx3);"><div style="font-size:2.5rem;opacity:.4;margin-bottom:.5rem;">&#9733;</div>' +
        '<h4 style="color:var(--tx2);margin-bottom:.3rem;">No ratings yet</h4><p style="font-size:.82rem;">After a sale, the buyer and the seller can rate each other from their chat.</p></div>';
    } catch (err) {
      $("revlist").innerHTML = '<p style="color:var(--er);">' + esc(err.message) + "</p>";
    }
  }

  // ---------------------------------------------------------------- events

  document.addEventListener("click", async function (e) {
    var tab = e.target.closest("[data-tab]");
    if (tab) {
      swTab(tab.getAttribute("data-tab"));
      history.replaceState(null, "", window.location.pathname + window.location.search + "#" + tab.getAttribute("data-tab"));
      return;
    }
    var act = e.target.closest("[data-act]");
    if (!act || !isMe) return;
    var id = Number(act.getAttribute("data-id"));
    var l = myListings.filter(function (x) { return x.id === id; })[0];
    if (!l) return;
    if (await GIKI.listingAction(act.getAttribute("data-act"), l)) { loadListings(); refreshStats(); }
  });

  document.addEventListener("giki:saved", function (e) {
    if (!isMe) return;
    if (!e.detail.saved) {
      savedListings = savedListings.filter(function (l) { return l.id !== e.detail.id; });
      renderSaved();
    } else {
      loadSaved();
    }
  });

  document.addEventListener("giki:rated", function () { loadRatings(); refreshStats(); });

  function tabFromHash() {
    var h = window.location.hash.replace("#", "");
    if (h === "reviews") h = "ratings";  // old links
    if (["listings", "saved", "ratings"].indexOf(h) !== -1) swTab(h);
  }
  window.addEventListener("hashchange", tabFromHash);

  GIKI.boot({ active: "profile.html" }).then(async function (me) {
    var qid = parseInt(GIKI.qs("id"), 10);
    isMe = !qid || qid === me.id;
    if (!isMe) {
      try {
        profile = (await GIKI.api("GET", "/users/" + qid)).user;
      } catch (err) {
        if (err.redirecting) return;
        document.querySelector(".phd").hidden = true;
        document.querySelector(".wrap").innerHTML = GIKI.emptyState("&#128100;", "Profile not found",
          'This account doesn\'t exist or is no longer active. <a href="index.html" style="color:var(--pr);font-weight:600;">Back to the marketplace</a>');
        return;
      }
      $("tab-listings").textContent = "Listings";
      $("tab-saved").hidden = true;
    } else {
      profile = (await GIKI.api("GET", "/users/" + me.id)).user;
      $("newbtn").hidden = false;
      $("lfilter").hidden = false;
      $("lfilter").addEventListener("change", renderListings);
      loadSaved();
    }
    renderHeader();
    loadListings();
    loadRatings();
    tabFromHash();
  }).catch(GIKI.fail);
})();
