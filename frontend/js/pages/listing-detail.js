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
      if (L.state === "sold") return '<div class="note note-er">Marked as sold ' + esc(GIKI.timeAgo(L.sold_at)) + ". Sold is final.</div>";
      if (L.state === "expired") return '<div class="note note-wn">This listing expired ' + esc(GIKI.fmtDate(L.expires_at)) + ". Renew it to make it visible again.</div>";
      if (L.state === "reserved") return '<div class="note note-wn">Reserved for a buyer<div style="font-weight:400;font-size:.76rem;margin-top:.2rem;">It stays listed but shows as reserved, and doesn\'t expire. Make it available again if the buyer changes their mind.</div></div>';
      var days = GIKI.daysUntil(L.expires_at);
      return '<div class="note note-ok">&#10003; Your Listing &mdash; visible to all GIKI students<div style="font-weight:400;font-size:.76rem;margin-top:.2rem;">Expires in ' +
        days + " day" + (days !== 1 ? "s" : "") + " (" + esc(GIKI.fmtDate(L.expires_at)) + ")</div></div>";
    }
    if (L.state === "sold") return '<div class="note note-er">This item has been sold</div>';
    if (L.state === "reserved") return '<div class="note note-wn">Reserved for another buyer<div style="font-weight:400;font-size:.76rem;margin-top:.2rem;">You can still message the seller in case it falls through.</div></div>';
    if (L.state === "expired") return '<div class="note note-wn">This listing has expired</div>';
    return "";
  }

  function actionsHtml() {
    var h = '<div class="dacts">' + stateNote();
    if (L.is_owner) {
      if (L.state !== "removed") {
        h += '<a href="create-listing.html?edit=' + L.id + '" class="btn btn-ol btn-fw">&#9998; Edit Listing</a>';
        GIKI.actionsFor(L).forEach(function (a) {
          h += '<button class="btn ' + (a === "renew" ? "btn-pr" : "btn-gh") + ' btn-fw" data-act="' + a + '">' + GIKI.actionLabel(a) + "</button>";
        });
        if (L.inquiries) {
          h += '<a href="messages.html" class="btn btn-gh btn-fw">&#128172; ' + L.inquiries + " buyer" + (L.inquiries !== 1 ? "s have" : " has") + " messaged you</a>";
        }
      }
      h += '<button class="btn btn-gh btn-fw" data-act="delete" style="color:var(--er);">&#128465; Delete Listing</button>';
    } else if (L.conversation_id) {
      h += '<a class="btn btn-pr btn-lg btn-fw" href="messages.html?c=' + L.conversation_id + '">&#128172; Continue Chat</a>';
    } else if (L.state === "active" || L.state === "reserved") {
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
      reserved: '<span class="bdg bf">Reserved</span>',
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
        '<div class="dpr">' + GIKI.price(L.price) +
          (L.negotiable ? ' <span class="neg-chip" title="The seller is open to offers">Negotiable</span>' :
            ' <span class="neg-chip fixed" title="The seller wants this price">Fixed price</span>') + "</div>" +
        '<p style="font-size:.83rem;color:var(--tx2);margin:1rem 0;line-height:1.7;white-space:pre-wrap;">' + desc + "</p>" +
        (L.clear_out ? '<p style="font-size:.8rem;margin-bottom:.82rem;"><a class="co-chip" href="clear-outs.html?id=' + L.clear_out.id + '">&#129529; ' +
          esc(L.clear_out.tag) + "</a> &nbsp;Pickup " + esc(GIKI.pickupText(L.clear_out)) + "</p>" : "") +
        '<div class="sc" style="margin-bottom:.82rem;">' +
          '<a class="sav" href="profile.html?id=' + s.id + '" title="View profile">' + esc(s.initials) + "</a>" +
          "<div>" +
            '<a class="seller-link" href="profile.html?id=' + s.id + '"><div class="snm">' + esc(s.name) + (L.is_owner ? " (you)" : "") + ' <span class="vrf">&#10003; Verified</span></div></a>' +
            '<div class="sdt">' + esc(GIKI.deptYear(s)) + "</div>" +
            (s.phone ? '<div class="sdt">&#128222; <a href="tel:' + esc(s.phone) + '">' + esc(s.phone) + "</a></div>" : "") +
            '<div class="srt srt-link" data-ratings="' + s.id + '" data-name="' + esc(s.name) + '" title="View all ratings">' + GIKI.stars(r.avg) +
              '&nbsp;<span style="font-size:.73rem;color:var(--tx3);">(' + r.count + " rating" + (r.count !== 1 ? "s" : "") + ")</span></div>" +
          "</div>" +
        "</div>" +
        GIKI.safetyTip() +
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
      GIKI.openReport("Report Listing", "/listings/" + L.id, GIKI.meta.report_reasons, function () {
        L.has_reported = true;
        render();
      });
    } else {
      updated = await GIKI.listingAction(a, L);
      if (updated === true) window.location.href = "profile.html#listings";
      else if (updated) { L = Object.assign(L, updated); render(); }
    }
  });

  // The heart button on this page shows text, not just an icon.
  document.addEventListener("giki:saved", function (e) {
    var b = $("savbtndet");
    if (b && e.detail.id === L.id) b.innerHTML = e.detail.saved ? "&#9829; Saved" : "&#9825; Save Listing";
  });

  if (!id) { GIKI.boot().then(function () { notFound(); }).catch(GIKI.fail); return; }
  GIKI.boot().then(load).catch(GIKI.fail);
})();
