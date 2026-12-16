/* Listing detail page: photos, details, seller, chat / save / report, and the
 * seller's own management actions. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var L = null;
  var id = parseInt(GIKI.qs("id"), 10);

  function notFound(msg) {
    document.title = "Not found — GIKI Marketplace";
    $("bcrumb").hidden = true;
    $("det").innerHTML = '<div style="grid-column:1/-1;">' + GIKI.emptyState("&#128270;", "Listing not available",
      esc(msg || "This listing doesn't exist or was removed.") + ' <a href="index.html" style="color:var(--pr);font-weight:600;">Back to the marketplace</a>') + "</div>";
  }

  function stateNote() {
    if (L.state === "removed") {
      return '<div class="note note-er">This listing was removed by a moderator' +
        (L.removed_reason ? ": " + esc(L.removed_reason) : "") + ". It is hidden from everyone else.</div>";
    }
    if (L.is_owner) {
      if (L.state === "sold") return '<div class="note note-er">Marked as sold ' + esc(GIKI.timeAgo(L.sold_at)) + ". Relist it if the sale fell through.</div>";
      if (L.state === "expired") return '<div class="note note-wn">This listing expired ' + esc(GIKI.fmtDate(L.expires_at)) + ". Relist it to make it visible again.</div>";
      var days = GIKI.daysUntil(L.expires_at);
      return '<div class="note note-ok">&#10003; Your Listing &mdash; visible to all GIKI students<div style="font-weight:400;font-size:.76rem;margin-top:.2rem;">Expires in ' +
        days + " day" + (days !== 1 ? "s" : "") + " (" + esc(GIKI.fmtDate(L.expires_at)) + ")</div></div>";
    }
    if (L.state === "sold") return '<div class="note note-er">This item has been sold</div>';
    if (L.state === "expired") return '<div class="note note-wn">This listing has expired</div>';
    return "";
  }

  function actionsHtml() {
    var h = '<div class="dacts">' + stateNote();
    if (L.is_owner) {
      if (L.state !== "removed") {
        h += '<a href="create-listing.html?edit=' + L.id + '" class="btn btn-ol btn-fw">&#9998; Edit Listing</a>';
        if (L.state === "active" || L.state === "expired") h += '<button class="btn btn-gh btn-fw" data-act="sold">&#10003; Mark as Sold</button>';
        if (L.state === "sold" || L.state === "expired") h += '<button class="btn btn-pr btn-fw" data-act="relist">&#8635; Relist</button>';
        if (L.inquiries) {
          h += '<a href="messages.html" class="btn btn-gh btn-fw">&#128172; ' + L.inquiries + " buyer" + (L.inquiries !== 1 ? "s have" : " has") + " messaged you</a>";
        }
      }
      h += '<button class="btn btn-gh btn-fw" data-act="delete" style="color:var(--er);">&#128465; Delete Listing</button>';
    } else if (L.conversation_id) {
      h += '<a class="btn btn-pr btn-lg btn-fw" href="messages.html?c=' + L.conversation_id + '">&#128172; Continue Chat</a>';
    } else if (L.state === "active") {
      h += '<button class="btn btn-pr btn-lg btn-fw" data-act="chat">&#128172; Chat with Seller</button>';
    }
    return h + "</div>";
  }

  function render() {
    document.title = L.title + " — GIKI Marketplace";
    $("bccat").textContent = L.category;
    $("bccat").href = "index.html?cat=" + encodeURIComponent(L.category);
    $("bctitle").textContent = L.title;

    var imgs = L.images || [];
    var main = imgs.length ? '<img id="main-img" src="' + esc(imgs[0].url) + '" alt="' + esc(L.title) + '" onerror="this.parentNode.classList.add(\'noimg\')">' : "";
    var thumbs = imgs.length > 1 ? '<div class="thgal">' + imgs.map(function (im, i) {
      return '<button class="thgitem' + (i === 0 ? " sel" : "") + '" data-img="' + i + '" aria-label="Photo ' + (i + 1) + '"><img src="' + esc(im.url) + '" alt=""></button>';
    }).join("") + "</div>" : "";
    var spots = (L.spots || []).map(function (s) { return '<span class="bdg bp" style="font-size:.67rem;">&#128205; ' + esc(s) + "</span>"; }).join(" ");
    var stateBadge = { active: '<span class="bdg ba">Available</span>', sold: '<span class="bdg bs">SOLD</span>',
      expired: '<span class="bdg bf">Expired</span>', removed: '<span class="bdg bs">Removed</span>' }[L.state] || "";
    var s = L.seller, r = s.rating;
    var desc = L.description ? esc(L.description) : '<span class="muted">No description provided.</span>';

    $("det").innerHTML =
      "<div>" +
        '<div class="dimg" style="background:' + GIKI.pal(L.id) + '">' + main + '<span class="fb">' + esc(L.icon) + "</span></div>" +
        thumbs +
        '<div class="card" style="margin-top:.9rem;"><div class="cb">' +
          '<p style="font-size:.82rem;font-weight:600;margin-bottom:.52rem;">Item Details</p>' +
          '<div class="irow"><span class="ilbl">Category</span><span class="ival">' + esc(L.category) + "</span></div>" +
          '<div class="irow"><span class="ilbl">Condition</span><span class="ival">' + GIKI.condBadge(L.condition) + "</span></div>" +
          '<div class="irow"><span class="ilbl">Posted</span><span class="ival" title="' + esc(new Date(L.created_at).toLocaleString()) + '">' + esc(GIKI.timeAgo(L.created_at)) + "</span></div>" +
          '<div class="irow"><span class="ilbl">Views</span><span class="ival">' + L.views + " view" + (L.views !== 1 ? "s" : "") + "</span></div>" +
          '<div class="irow"><span class="ilbl">Meetup Spots</span><span class="ival" style="display:flex;gap:.3rem;flex-wrap:wrap;">' + spots + "</span></div>" +
        "</div></div>" +
      "</div>" +
      "<div>" +
        '<div style="display:flex;gap:.4rem;flex-wrap:wrap;margin-bottom:.46rem;">' + GIKI.condBadge(L.condition) + stateBadge + "</div>" +
        '<h1 style="font-family:\'Playfair Display\',serif;font-size:1.3rem;font-weight:700;margin-bottom:.42rem;line-height:1.3;">' + esc(L.title) + "</h1>" +
        '<div class="dpr">' + GIKI.price(L.price) + "</div>" +
        '<p style="font-size:.83rem;color:var(--tx2);margin:1rem 0;line-height:1.7;white-space:pre-wrap;">' + desc + "</p>" +
        '<div class="sc" style="margin-bottom:.82rem;">' +
          '<a class="sav" href="profile.html?id=' + s.id + '" title="View profile">' + esc(s.initials) + "</a>" +
          "<div>" +
            '<a class="seller-link" href="profile.html?id=' + s.id + '"><div class="snm">' + esc(s.name) + (L.is_owner ? " (you)" : "") + ' <span class="vrf">&#10003; Verified</span></div></a>' +
            '<div class="sdt">' + esc(s.dept) + " &middot; Year " + esc(s.year) + "</div>" +
            '<div class="srt srt-link" data-reviews="' + s.id + '" data-name="' + esc(s.name) + '" title="View all reviews">' + GIKI.stars(r.avg) +
              '&nbsp;<span style="font-size:.73rem;color:var(--tx3);">(' + r.count + " review" + (r.count !== 1 ? "s" : "") + ")</span></div>" +
          "</div>" +
        "</div>" +
        actionsHtml() +
        (L.is_owner ? "" :
          '<div style="display:flex;justify-content:space-between;align-items:center;margin-top:.82rem;">' +
            '<button id="savbtndet" data-save="' + L.id + '" class="btn btn-gh btn-sm' + (L.is_saved ? " saved" : "") + '">' + (L.is_saved ? "&#9829; Saved" : "&#9825; Save Listing") + "</button>" +
            (L.has_reported ? '<span class="hint">&#128681; You reported this listing</span>' :
              '<button data-act="report" class="btn btn-gh btn-sm" style="color:var(--tx3);">&#128681; Report</button>') +
          "</div>") +
      "</div>";
  }

  async function load() {
    try {
      var r = await GIKI.api("GET", "/listings/" + id);
      L = r.listing;
      render();
    } catch (err) {
      if (err.redirecting) return;
      if (err.status === 404) notFound(err.message);
      else { notFound("Couldn't load this listing."); GIKI.fail(err); }
    }
  }

  async function startChat(btn) {
    GIKI.setBusy(btn, true, "Opening chat…");
    try {
      var r = await GIKI.api("POST", "/conversations", { listing_id: L.id });
      window.location.href = "messages.html?c=" + r.conversation_id;
    } catch (err) {
      GIKI.setBusy(btn, false);
      GIKI.fail(err);
    }
  }

  async function submitReport() {
    var btn = $("rep-submit");
    GIKI.setBusy(btn, true, "Submitting…");
    try {
      await GIKI.api("POST", "/listings/" + L.id + "/report", { reason: $("rep-reason").value, details: $("rep-details").value.trim() });
      GIKI.closeMdl("rep-mdl");
      GIKI.toast("Report submitted. Thanks for keeping the marketplace safe.", "ok", 4000);
      L.has_reported = true;
      render();
    } catch (err) {
      GIKI.fail(err);
      if (err.status === 409) { GIKI.closeMdl("rep-mdl"); L.has_reported = true; render(); }
    } finally {
      GIKI.setBusy(btn, false);
    }
  }

  document.addEventListener("click", async function (e) {
    var thumb = e.target.closest("[data-img]");
    if (thumb) {
      var i = Number(thumb.getAttribute("data-img"));
      $("main-img").parentNode.classList.remove("noimg");
      $("main-img").src = L.images[i].url;
      document.querySelectorAll(".thgitem").forEach(function (t) { t.classList.remove("sel"); });
      thumb.classList.add("sel");
      return;
    }
    var act = e.target.closest("[data-act]");
    if (!act || !L) return;
    var a = act.getAttribute("data-act"), updated;
    if (a === "chat") startChat(act);
    else if (a === "report") {
      $("rep-details").value = "";
      $("rep-reason").selectedIndex = 0;
      GIKI.openMdl("rep-mdl");
    } else if (a === "sold") {
      updated = await GIKI.markSold(L);
      if (updated) { L = Object.assign(L, updated); render(); }
    } else if (a === "relist") {
      updated = await GIKI.relist(L);
      if (updated) { L = Object.assign(L, updated); render(); }
    } else if (a === "delete") {
      if (await GIKI.deleteListing(L)) window.location.href = "profile.html#listings";
    }
  });

  // The heart button on this page shows text, not just an icon.
  document.addEventListener("giki:saved", function (e) {
    var b = $("savbtndet");
    if (b && e.detail.id === L.id) b.innerHTML = e.detail.saved ? "&#9829; Saved" : "&#9825; Save Listing";
  });

  if (!id) { GIKI.boot().then(function () { notFound(); }).catch(GIKI.fail); return; }
  GIKI.boot().then(function () {
    $("rep-reason").innerHTML = GIKI.meta.report_reasons.map(function (x) {
      return '<option value="' + esc(x) + '">' + esc(x) + "</option>";
    }).join("");
    $("rep-submit").addEventListener("click", submitReport);
    return load();
  }).catch(GIKI.fail);
})();
