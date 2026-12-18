/* Messages: conversation list, chat thread with polling, meetup proposals. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var convos = [];
  var active = null;          // {conversation, messages}
  var activeId = null;
  var signature = "";
  var pollTimer = null, listTimer = null;
  var meetSpot = null;
  var loadSeq = 0;

  var QUICK = ["Hi! Is this still available?", "Would you take a lower price?", "When and where can we meet?"];
  var QUICK_WANTED = ["Hi! I have one of these. Are you still looking?", "What price did you have in mind?"];

  // ---------------------------------------------------------------- list

  function previewText(c) {
    if (!c.last_message) return "No messages yet";
    return (c.last_message_mine ? "You: " : "") + c.last_message;
  }

  function renderList() {
    var cl = $("clist");
    if (!convos.length) {
      cl.innerHTML = '<div style="padding:1.6rem 1rem;text-align:center;color:var(--tx3);font-size:.82rem;">' +
        '<div style="font-size:2rem;opacity:.4;margin-bottom:.4rem;">&#128172;</div>No conversations yet.<br>' +
        'Open a listing and tap <b>Chat with Seller</b>.<br><a href="index.html" style="color:var(--pr);font-weight:600;">Browse listings</a></div>';
      return;
    }
    cl.innerHTML = convos.map(function (c) {
      return '<div class="citem' + (c.id === activeId ? " on" : "") + '" data-conv="' + c.id + '" role="button" tabindex="0">' +
        '<div class="cav">' + esc(c.other.initials) + "</div>" +
        '<div style="flex:1;min-width:0;">' +
          '<div class="cnm">' + esc(c.other.name) + ' <span style="font-size:.69rem;font-weight:400;color:var(--tx3);">' + esc(c.other.dept) + (c.other.year ? "&middot;Y" + esc(c.other.year) : "") + "</span></div>" +
          '<div class="cpre" style="font-weight:600;color:var(--tx2);">' + esc(c.listing.icon) + " " + esc(c.listing.title) + "</div>" +
          '<div class="cpre"' + (c.unread ? ' style="color:var(--tx);font-weight:600;"' : "") + ">" + esc(previewText(c)) + "</div>" +
        "</div>" +
        '<div style="text-align:right;flex-shrink:0;">' +
          '<div class="ctm">' + esc(GIKI.timeAgo(c.last_message_at || c.created_at)) + "</div>" +
          (c.unread ? '<span class="cnt-bdg">' + c.unread + "</span>" : "") +
        "</div></div>";
    }).join("");
  }

  async function loadList() {
    try {
      var r = await GIKI.api("GET", "/conversations");
      convos = r.conversations;
      renderList();
      GIKI.refreshUnread();
    } catch (err) {
      if (!err.redirecting) $("clist").innerHTML = '<div style="padding:1rem;color:var(--er);font-size:.82rem;">' + esc(err.message) + "</div>";
    }
  }

  // ---------------------------------------------------------------- thread

  function meetupCard(m) {
    var mt = m.meetup, acts = "", status;
    if (mt.status === "proposed") {
      status = mt.mine ? "Waiting for a reply" : "Proposed to you";
      acts = mt.mine ? '<button class="btn btn-gh btn-sm" data-meet="cancel" data-mid="' + mt.id + '">Withdraw</button>' :
        '<button class="btn btn-ok btn-sm" data-meet="accept" data-mid="' + mt.id + '">Accept</button>' +
        '<button class="btn btn-gh btn-sm" data-meet="decline" data-mid="' + mt.id + '">Decline</button>';
    } else if (mt.status === "accepted") {
      status = "&#10003; Confirmed";
      acts = '<button class="btn btn-gh btn-sm" data-meet="cancel" data-mid="' + mt.id + '">Cancel meetup</button>';
    } else {
      status = mt.status === "declined" ? "Declined" : "Cancelled";
    }
    var past = new Date(mt.meet_at).getTime() < Date.now();
    if (past && mt.status !== "accepted") acts = "";
    return '<div class="meet-card"><div class="mh">&#128197; Meetup ' + (mt.mine ? "proposal" : "request") + "</div>" +
      '<div class="mw">&#128205; ' + esc(mt.spot) + "</div>" +
      '<div class="mtm">' + esc(GIKI.fmtDateTime(mt.meet_at)) + (past ? " (past)" : "") + "</div>" +
      '<div class="mtm" style="margin-top:.2rem;font-weight:600;' + (mt.status === "accepted" ? "color:var(--ok);" : mt.status === "proposed" ? "" : "color:var(--tx3);") + '">' + status + "</div>" +
      (acts ? '<div class="ma">' + acts + "</div>" : "") + "</div>";
  }

  function messageHtml(m) {
    if (m.kind === "system") {
      return '<div class="msg-sys">' + esc(m.body) + " &middot; " + esc(GIKI.fmtChatTime(m.created_at)) + "</div>";
    }
    var dir = m.mine ? "out" : "in";
    var inner = m.kind === "meetup" && m.meetup ? meetupCard(m) : '<div class="mb">' + esc(m.body) + "</div>";
    return '<div class="msg ' + dir + '"><div>' + inner + '<div class="mt">' + esc(GIKI.fmtChatTime(m.created_at)) + "</div></div></div>";
  }

  function listingNote(c) {
    var s = c.listing.state;
    if (s === "reserved") return "This item is reserved.";
    if (s === "wanted_closed") return "This wanted post is closed.";
    if (s === "sold") return "This item has been marked as sold.";
    if (s === "expired") return "This listing has expired.";
    if (s === "removed") return "This listing was removed by a moderator.";
    if (s === "deleted") return "The seller deleted this listing.";
    return "";
  }

  // Once the listing is sold, buyer and seller rate each other once (FR-45).
  function ratingHtml(c) {
    var r = c.rating || {};
    if (r.can_rate) {
      return '<button class="btn btn-ol btn-sm" id="revbtn" style="font-size:.75rem;">&#9733; Rate ' + esc(c.other.name.split(" ")[0]) + "</button>";
    }
    if (r.given && r.given.to_this_person) {
      return '<span class="hint" title="You rated this trade" style="font-size:.74rem;white-space:nowrap;">You rated: ' + GIKI.starRow(r.given.score) + "</span>";
    }
    if (c.listing.state === "sold" && r.reason) {
      return '<span class="hint" title="' + esc(r.reason) + '" style="font-size:.72rem;max-width:12rem;">' + esc(r.reason) + "</span>";
    }
    return "";
  }

  function renderThread(keepInput) {
    var c = active.conversation, msgs = active.messages;
    var isWanted = c.listing.state === "wanted" || c.listing.state === "wanted_closed";
    var draft = keepInput && $("msgin") ? $("msgin").value : "";
    var thumb = c.listing.image ? '<img src="' + esc(c.listing.image) + '" alt="">' : esc(c.listing.icon);
    var listingLink = c.listing.id && c.listing.state !== "deleted" && c.listing.state !== "removed" ?
      '<a href="listing-detail.html?id=' + c.listing.id + '" style="color:var(--pr);">' + esc(c.listing.title) + "</a>" : esc(c.listing.title);
    var note = listingNote(c);
    var canChat = c.other.active;
    var body = msgs.length ? msgs.map(messageHtml).join("") :
      '<div class="empty-ch" style="height:auto;margin:auto;text-align:center;"><div style="font-size:2rem;opacity:.4;">&#128075;</div>' +
      '<p style="font-size:.84rem;margin:.3rem 0 .7rem;">Say hi to ' + esc(c.other.name.split(" ")[0]) + (isWanted ? " and tell them what you have.</p>" : " about this item.</p>") +
      '<div style="display:flex;gap:.4rem;flex-wrap:wrap;justify-content:center;">' +
      (isWanted ? QUICK_WANTED : QUICK).map(function (q) { return '<button class="btn btn-gh btn-sm" data-quick="' + esc(q) + '">' + esc(q) + "</button>"; }).join("") + "</div></div>";

    $("cpan").innerHTML =
      '<div class="chd" style="justify-content:space-between;">' +
        '<div class="chd-info">' +
          '<button class="back-btn" id="backbtn" aria-label="Back to conversations">&larr;</button>' +
          '<div class="cic">' + thumb + "</div>" +
          '<div style="min-width:0;">' +
            '<div style="font-weight:600;font-size:.86rem;"><a href="profile.html?id=' + c.other.id + '">' + esc(c.other.name) + "</a>" + (canChat ? ' <span class="vrf">&#10003; Verified</span>' : "") + "</div>" +
            '<div style="font-size:.73rem;color:var(--tx3);">' + (c.other.year ? esc(GIKI.deptYear(c.other)) + " &middot; " : "") +
              (c.role === "buyer" ? "Seller" : "Buyer") + " &middot; Re: " + listingLink +
              (c.listing.price ? " (" + esc(GIKI.price(c.listing.price)) + ")" : "") + "</div>" +
          "</div>" +
        "</div>" +
        '<div class="chd-acts">' +
          (canChat ? '<button class="btn btn-gh btn-sm" id="meetbtn" style="font-size:.75rem;">&#128197; Meetup</button>' : "") +
          ratingHtml(c) +
        "</div>" +
      "</div>" +
      GIKI.safetyTip() +
      (note ? '<div style="background:#FFFBEB;border-bottom:1px solid #FDE68A;color:#92400e;font-size:.76rem;padding:.4rem 1.05rem;">' + esc(note) + "</div>" : "") +
      '<div class="cmsgs" id="cmsgs" aria-live="polite">' + body + "</div>" +
      (canChat ?
        '<form class="cinp" id="msgform">' +
          '<input type="text" id="msgin" placeholder="Type a message&hellip;" maxlength="2000" autocomplete="off" aria-label="Message">' +
          '<button class="sndbtn" type="submit" aria-label="Send">&#10148;</button>' +
        "</form>" :
        '<div class="cinp" style="color:var(--tx3);font-size:.8rem;">This user\'s account is no longer active.</div>');

    var box = $("cmsgs");
    box.scrollTop = box.scrollHeight;
    if (canChat) {
      $("msgin").value = draft;
      $("msgform").addEventListener("submit", function (e) { e.preventDefault(); send($("msgin").value); });
      $("meetbtn").addEventListener("click", openMeet);
    }
    if ($("revbtn")) {
      $("revbtn").addEventListener("click", function () {
        GIKI.openRatingModal({ conversationId: c.id, otherName: c.other.name, role: c.role, listingTitle: c.listing.title });
      });
    }
    $("backbtn").addEventListener("click", closeThread);
  }

  function sigOf(r) {
    return r.messages.map(function (m) { return m.id + (m.meetup ? m.meetup.status : ""); }).join(",") +
      "|" + r.conversation.listing.state + "|" + r.conversation.other.active + "|" + JSON.stringify(r.conversation.rating || null);
  }

  async function openConv(id, opts) {
    opts = opts || {};
    var seq = ++loadSeq;
    if (!opts.silent) {
      activeId = id;
      $("mlay").classList.add("has-active");
      renderList();
      if (!active || active.conversation.id !== id) {
        $("cpan").innerHTML = '<div class="empty-ch"><span class="spin"></span></div>';
      }
      history.replaceState(null, "", "messages.html?c=" + id);
    }
    try {
      var r = await GIKI.api("GET", "/conversations/" + id);
      if (seq !== loadSeq || activeId !== id) return;
      var sig = sigOf(r);
      var changed = !active || active.conversation.id !== id || sig !== signature;
      var focused = document.activeElement && document.activeElement.id === "msgin";
      active = r;
      signature = sig;
      if (changed) {
        renderThread(opts.silent);
        if (focused || !opts.silent) { var mi = $("msgin"); if (mi && window.innerWidth > 720) mi.focus(); }
      }
      // It's now read: update the list's unread badge locally.
      var c = convos.filter(function (x) { return x.id === id; })[0];
      if (c && c.unread) { c.unread = 0; renderList(); GIKI.refreshUnread(); }
      if (!c && !opts.silent) loadList();
    } catch (err) {
      if (err.redirecting || seq !== loadSeq) return;
      if (err.status === 404) {
        GIKI.toast("That conversation doesn't exist.", "er");
        closeThread();
      } else if (!opts.silent) {
        GIKI.fail(err);
      }
    }
  }

  function closeThread() {
    activeId = null;
    active = null;
    signature = "";
    loadSeq++;
    $("mlay").classList.remove("has-active");
    $("cpan").innerHTML = '<div class="empty-ch"><div style="font-size:2.5rem;opacity:.35;margin-bottom:.5rem;">&#128172;</div><p style="font-size:.87rem;">Select a conversation to start chatting</p></div>';
    history.replaceState(null, "", "messages.html");
    renderList();
  }

  async function send(text) {
    text = (text || "").trim();
    if (!text || !active) return;
    var id = active.conversation.id, inp = $("msgin");
    if (inp) inp.value = "";
    try {
      await GIKI.api("POST", "/conversations/" + id + "/messages", { body: text });
      await openConv(id, { silent: true });
      loadList();
    } catch (err) {
      if (inp && !inp.value) inp.value = text;  // give the text back so it isn't lost
      GIKI.fail(err);
    }
  }

  // ---------------------------------------------------------------- meetups

  function toLocalInput(d) {
    var pad = function (n) { return String(n).padStart(2, "0"); };
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + "T" + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function renderSpotPick(spots) {
    $("spot-pick").innerHTML = spots.map(function (s) { return GIKI.spotOption(s, s === meetSpot); }).join("");
  }

  function meetSpots() {
    var spots = (active.conversation.listing.spots || []).slice();
    GIKI.meta.spots.forEach(function (s) { if (spots.indexOf(s) === -1) spots.push(s); });
    return spots;
  }

  function openMeet() {
    if (!active) return;
    var spots = meetSpots();
    meetSpot = spots[0] || null;
    renderSpotPick(spots);
    var soon = new Date(Date.now() + 60 * 60 * 1000);
    soon.setMinutes(soon.getMinutes() < 30 ? 30 : 60, 0, 0);
    $("meetdt").min = toLocalInput(new Date());
    $("meetdt").max = toLocalInput(new Date(Date.now() + GIKI.meta.limits.meetup_days_ahead * 86400000));
    $("meetdt").value = toLocalInput(soon);
    GIKI.fieldErrors(null, { spot: [null, "meet-spot-e"], meet_at: ["meetdt", "meetdt-e"] });
    GIKI.openMdl("meet-mdl");
  }

  async function submitMeet() {
    var map = { spot: [null, "meet-spot-e"], meet_at: ["meetdt", "meetdt-e"] };
    var local = {};
    if (!meetSpot) local.spot = "Please select a meetup spot.";
    var v = $("meetdt").value, when = v ? new Date(v) : null;
    if (!when || isNaN(when.getTime())) local.meet_at = "Please pick a date and time.";
    else if (when.getTime() <= Date.now()) local.meet_at = "The meetup time must be in the future.";
    GIKI.fieldErrors({ fields: local }, map);
    if (Object.keys(local).length) return;
    var btn = $("meet-submit");
    GIKI.setBusy(btn, true, "Sending…");
    try {
      await GIKI.api("POST", "/conversations/" + active.conversation.id + "/meetups", { spot: meetSpot, meet_at: when.toISOString() });
      GIKI.closeMdl("meet-mdl");
      GIKI.toast("Meetup proposed at " + meetSpot + " on " + GIKI.fmtDateTime(when.toISOString()), "ok", 5000);
      await openConv(active.conversation.id, { silent: true });
      loadList();
    } catch (err) {
      if (!GIKI.fieldErrors(err, map)) GIKI.fail(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  }

  async function respondMeet(btn) {
    var action = btn.getAttribute("data-meet"), mid = btn.getAttribute("data-mid");
    if (action === "cancel") {
      var ok = await GIKI.confirm("Cancel this meetup?", "The other person will see that it was cancelled.", "Cancel Meetup", true);
      if (!ok) return;
    }
    GIKI.setBusy(btn, true, "…");
    try {
      await GIKI.api("POST", "/meetups/" + mid + "/respond", { action: action });
      GIKI.toast({ accept: "Meetup confirmed!", decline: "Meetup declined", cancel: "Meetup cancelled" }[action], action === "accept" ? "ok" : undefined);
      await openConv(active.conversation.id, { silent: true });
      loadList();
    } catch (err) {
      GIKI.setBusy(btn, false);
      GIKI.fail(err);
      if (active) openConv(active.conversation.id, { silent: true });
    }
  }

  // ---------------------------------------------------------------- wiring

  function startPolling() {
    clearInterval(pollTimer);
    clearInterval(listTimer);
    pollTimer = setInterval(function () {
      if (!document.hidden && activeId) openConv(activeId, { silent: true });
    }, 4000);
    listTimer = setInterval(function () { if (!document.hidden) loadList(); }, 15000);
  }

  GIKI.boot({ active: "messages.html" }).then(async function () {
    $("clist").addEventListener("click", function (e) {
      var it = e.target.closest("[data-conv]");
      if (it) openConv(Number(it.getAttribute("data-conv")));
    });
    $("clist").addEventListener("keydown", function (e) {
      var it = e.target.closest("[data-conv]");
      if (it && e.key === "Enter") openConv(Number(it.getAttribute("data-conv")));
    });
    $("cpan").addEventListener("click", function (e) {
      var q = e.target.closest("[data-quick]");
      if (q) { send(q.getAttribute("data-quick")); return; }
      var mb = e.target.closest("[data-meet]");
      if (mb) respondMeet(mb);
    });
    $("spot-pick").addEventListener("click", function (e) {
      var o = e.target.closest("[data-spot]");
      if (!o) return;
      meetSpot = o.getAttribute("data-spot");
      renderSpotPick(meetSpots());
    });
    $("meet-submit").addEventListener("click", submitMeet);
    document.addEventListener("giki:rated", function () {
      if (activeId) openConv(activeId, { silent: true });
    });
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) { loadList(); if (activeId) openConv(activeId, { silent: true }); }
    });

    await loadList();
    var c = parseInt(GIKI.qs("c"), 10);
    if (c) openConv(c);
    startPolling();
  }).catch(GIKI.fail);
})();
