/* Profile: your own (listings you manage, saved items, reviews received) or
 * another student's public profile (profile.html?id=N). */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var profile = null, isMe = true;
  var myListings = [], savedListings = [];

  function swTab(name) {
    if (!isMe && name === "saved") name = "listings";
    ["listings", "saved", "reviews"].forEach(function (t) {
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
      $("profacts").innerHTML = '<button class="btn btn-sm" id="revthis" style="background:var(--ac);color:#fff;border-color:var(--ac);">&#9998; Review ' + esc(u.name.split(" ")[0]) + "</button>" +
        '<button class="btn btn-sm" id="repthis"' + (u.has_reported ? " disabled" : "") + ' style="background:rgba(255,255,255,.15);color:#fff;border-color:rgba(255,255,255,.35);">&#128681; ' + (u.has_reported ? "Reported" : "Report") + "</button>";
      $("revthis").addEventListener("click", openReviewForProfile);
      $("repthis").addEventListener("click", function () {
        GIKI.openReport("Report " + u.name, "/users/" + u.id, GIKI.meta.user_report_reasons, function () {
          profile.has_reported = true;
          renderHeader();
        });
      });
    }
  }

  function openReviewForProfile() {
    GIKI.openReviewModal({ sellerId: profile.id, sellerName: profile.name });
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
      return;
    }
    g.innerHTML = savedListings.map(function (l) { return GIKI.listingCard(l); }).join("");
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

  // ---------------------------------------------------------------- reviews

  async function loadReviews() {
    try {
      var r = await GIKI.api("GET", "/users/" + profile.id + "/reviews");
      $("revlbl").textContent = isMe ? "Reviews you have received" :
        (r.rating.count ? "⭐ " + r.rating.avg.toFixed(1) + " from " + r.rating.count + " review" + (r.rating.count !== 1 ? "s" : "") : "Reviews");
      $("revlist").innerHTML = r.reviews.length ?
        r.reviews.map(function (x) { return GIKI.reviewHtml(x, { deletable: true }); }).join("") :
        '<div style="text-align:center;padding:2.5rem;color:var(--tx3);"><div style="font-size:2.5rem;opacity:.4;margin-bottom:.5rem;">&#9733;</div>' +
        '<h4 style="color:var(--tx2);margin-bottom:.3rem;">No reviews yet</h4><p style="font-size:.82rem;">Reviews appear after buyers rate their experience.</p></div>';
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
    var del = e.target.closest("[data-del-review]");
    if (del) {
      if (!(await GIKI.confirm("Delete your review?", "This removes your review from " + profile.name + "'s profile.", "Delete", true))) return;
      try {
        await GIKI.api("DELETE", "/reviews/" + del.getAttribute("data-del-review"));
        GIKI.toast("Review deleted", "ok");
        loadReviews();
        refreshStats();
      } catch (err) { GIKI.fail(err); }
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

  document.addEventListener("giki:reviewed", function (e) {
    if (!isMe && e.detail.seller.id === profile.id) { loadReviews(); refreshStats(); }
  });

  window.addEventListener("hashchange", function () {
    var h = window.location.hash.replace("#", "");
    if (["listings", "saved", "reviews"].indexOf(h) !== -1) swTab(h);
  });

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
      $("revbtn").textContent = "✎ Review " + profile.name.split(" ")[0];
      $("revbtn").addEventListener("click", openReviewForProfile);
    } else {
      profile = (await GIKI.api("GET", "/users/" + me.id)).user;
      $("newbtn").hidden = false;
      $("lfilter").hidden = false;
      $("lfilter").addEventListener("change", renderListings);
      $("revbtn").addEventListener("click", function () { GIKI.openReviewModal({}); });
      loadSaved();
    }
    renderHeader();
    loadListings();
    loadReviews();
    var h = window.location.hash.replace("#", "");
    if (["listings", "saved", "reviews"].indexOf(h) !== -1) swTab(h);
  }).catch(GIKI.fail);
})();
