/* Moderation and administration.
 *
 * Moderators see the report queue and listings. Administrators also manage users, categories
 * and deletion requests, and can read the audit trail. The server enforces all of this; the
 * page only hides what wouldn't work. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var me = null, isAdmin = false;
  var reports = {};      // id -> report, as last loaded
  var current = null;    // the report in the decision dialog

  var STATE_BADGE = {
    active: '<span class="bdg ba">Active</span>', reserved: '<span class="bdg bf">Reserved</span>',
    sold: '<span class="bdg bu">Sold</span>', expired: '<span class="bdg bf">Expired</span>',
    removed: '<span class="bdg bs">Hidden</span>',
  };
  var LOADERS = { reports: loadReports, listings: loadListings, users: loadUsers, categories: loadCategories,
    deletions: loadDeletions, audit: function () { loadAudit(false); } };

  function rowMsg(tbody, html) {
    var cols = $(tbody).parentNode.querySelectorAll("th").length;
    $(tbody).innerHTML = '<tr><td colspan="' + cols + '" style="text-align:center;color:var(--tx3);padding:1.6rem;">' + html + "</td></tr>";
  }

  /** Fetch into a table: spinner, rows, the empty message, or the error. */
  async function fill(tbody, path, key, empty, row) {
    rowMsg(tbody, '<span class="spin"></span>');
    try {
      var items = (await GIKI.api("GET", path))[key];
      if (items.length) $(tbody).innerHTML = items.map(row).join("");
      else rowMsg(tbody, empty);
      return items;
    } catch (err) {
      rowMsg(tbody, esc(err.message));
      return [];
    }
  }

  function swTab(name) {
    document.querySelectorAll("[data-tab]").forEach(function (t) {
      var on = t.getAttribute("data-tab") === name;
      t.classList.toggle("on", on);
      $("p-" + t.getAttribute("data-tab")).classList.toggle("on", on);
    });
    LOADERS[name]();
  }

  async function loadStats() {
    try {
      var s = await GIKI.api("GET", "/admin/stats");
      var items = [
        ["Open reports", s.open_reports], ["Active listings", s.active_listings], ["Reserved", s.reserved_listings],
        ["Sold", s.sold_listings], ["Hidden", s.removed_listings],
      ];
      if (isAdmin) items.push(["Users", s.users], ["Suspended", s.suspended_users], ["Deletion requests", s.deletion_requests]);
      // This week's figures, from Monday 00:00 Pakistan time (FR-44).
      var since = new Date(s.week_start).toLocaleDateString("en-PK", { weekday: "short", day: "numeric", month: "short", timeZone: "Asia/Karachi" });
      var week = [["New listings", s.week.active_listings], ["Sold", s.week.sold_listings]];
      if (isAdmin) week.unshift(["New users", s.week.users]);
      function tiles(list) {
        return list.map(function (i) {
          return '<div class="card stat"><div class="sv">' + Number(i[1]).toLocaleString() + '</div><div class="sl">' + esc(i[0]) + "</div></div>";
        }).join("");
      }
      $("stats").innerHTML = tiles(items) +
        '<p class="stat-hd">This week <span>(since ' + esc(since) + ", 00:00 PKT)</span></p>" + tiles(week);
    } catch (err) { GIKI.fail(err); }
  }

  // ---------------------------------------------------------------- one-line question dialog

  /** opts: {title, text, label, value, max, button, danger}. save(value) may throw an API error. */
  function ask(opts, save) {
    $("ask-title").textContent = opts.title;
    $("ask-text").textContent = opts.text || "";
    $("ask-lbl").textContent = opts.label;
    var input = $("ask-in"), btn = $("ask-submit");
    input.value = opts.value || "";
    input.maxLength = opts.max;
    btn.textContent = opts.button;
    btn.className = "btn " + (opts.danger ? "btn-er" : "btn-pr");
    var show = function (msg) { GIKI.fieldErrors(msg ? { fields: { v: msg } } : null, { v: ["ask-in", "ask-in-e"] }); };
    show("");
    $("askform").onsubmit = async function (e) {
      e.preventDefault();
      GIKI.setBusy(btn, true, "Saving…");
      try {
        await save(input.value.trim());
        GIKI.closeMdl("ask-mdl");
      } catch (err) {
        if (!err.redirecting) show(err.message);
      } finally {
        GIKI.setBusy(btn, false);
      }
    };
    GIKI.openMdl("ask-mdl");
  }

  // ---------------------------------------------------------------- reports

  function subjectHtml(x) {
    var s = x.subject;
    var name = s.id ? '<a href="profile.html?id=' + s.id + '">' + esc(s.name) + "</a>" : esc(s.name);
    var h = x.kind === "listing" ?
      (x.listing.id ? '<a href="listing-detail.html?id=' + x.listing.id + '" style="color:var(--pr);font-weight:600;">' + esc(x.listing.title) + "</a>" :
        "<strong>" + esc(x.listing.title) + "</strong>") +
        (x.listing.status === "removed" || x.listing.status === "deleted" ? ' <span class="bdg bs">' + (x.listing.status === "removed" ? "Hidden" : "Deleted") + "</span>" : "") +
        '<div class="muted" style="font-size:.76rem;">by ' + name + "</div>" :
      "User <strong>" + name + "</strong>";
    if (s.status === "suspended") h += ' <span class="bdg bs">Suspended</span>';
    if (s.upheld_reports) {
      h += '<div style="font-size:.74rem;color:' + (s.repeat_offender ? "var(--er);font-weight:600" : "var(--tx2)") + ';">' +
        s.upheld_reports + " upheld report" + (s.upheld_reports !== 1 ? "s" : "") + " in 180 days</div>";
    }
    return h;
  }

  async function loadReports() {
    var list = await fill("rep-body", "/admin/reports?status=" + $("rep-status").value, "reports", "No reports here. &#127881;", function (x) {
      var s = x.subject, acts = "";
      if (x.status === "open") acts += '<button class="btn btn-pr btn-sm" data-decide="' + x.id + '">Decide</button>';
      if (s.repeat_offender && s.status === "active") {
        acts += '<button class="btn btn-gh btn-sm" style="color:var(--er);" data-offender="' + s.id + '" data-name="' + esc(s.name) + '">Suspend user</button>';
      }
      var decision = x.status === "open" ? "" :
        '<span class="bdg ' + (x.status === "upheld" ? "bs" : "bu") + '">' + esc(x.status) + "</span>" +
        '<div style="font-size:.76rem;color:var(--tx2);margin:.2rem 0;">' + esc(x.resolution_note) +
        (x.resolver_name ? '<div class="muted">' + esc(x.resolver_name) + ", " + esc(GIKI.fmtDate(x.resolved_at)) + "</div>" : "") + "</div>";
      return "<tr>" +
        "<td><strong>" + esc(x.reference) + '</strong><div class="muted" style="font-size:.74rem;white-space:nowrap;">' + esc(GIKI.timeAgo(x.created_at)) + "</div></td>" +
        "<td>" + subjectHtml(x) + "</td>" +
        "<td>" + (x.priority ? '<span class="bdg bs">&#9888; ' + esc(x.reason) + "</span>" : "<strong>" + esc(x.reason) + "</strong>") +
          (x.details ? '<div style="font-size:.76rem;color:var(--tx2);white-space:pre-wrap;">' + esc(x.details) + "</div>" : "") + "</td>" +
        "<td>" + esc(x.reporter.name) + (x.reporter.email ? '<div class="muted" style="font-size:.72rem;">' + esc(x.reporter.email) + "</div>" : "") + "</td>" +
        "<td>" + decision + '<div class="acts">' + acts + "</div></td></tr>";
    });
    reports = {};
    list.forEach(function (x) { reports[x.id] = x; });
  }

  var decMap = { action: [null, "dec-action-e"], note: ["dec-note", "dec-note-e"] };

  function openDecision(id) {
    current = reports[id];
    var canHide = current.kind === "listing" && current.listing.status !== "removed" && current.listing.status !== "deleted";
    $("dec-title").textContent = "Report " + current.reference;
    $("dec-text").textContent = current.reason + ": " + (current.kind === "listing" ? "“" + current.listing.title + "” by " : "") + current.subject.name;
    $("decform").reset();
    $("dec-hide-wrap").hidden = !canHide;
    $("dec-hide").checked = false;
    GIKI.fieldErrors(null, decMap);
    GIKI.openMdl("dec-mdl");
  }

  async function submitDecision(e) {
    e.preventDefault();
    var picked = document.querySelector("input[name=dec]:checked"), note = $("dec-note").value.trim(), local = {};
    if (!picked) local.action = "Choose uphold or dismiss.";
    if (note.length < 3) local.note = "Please give a reason (at least 3 characters).";
    GIKI.fieldErrors({ fields: local }, decMap);
    if (Object.keys(local).length) return;
    var btn = $("dec-submit"), r;
    GIKI.setBusy(btn, true, "Saving…");
    try {
      r = await GIKI.api("POST", "/admin/reports/" + current.id, {
        action: picked.value, note: note, hide_listing: picked.value === "uphold" && $("dec-hide").checked,
      });
    } catch (err) {
      if (!GIKI.fieldErrors(err, decMap)) GIKI.fail(err);
      return;
    } finally {
      GIKI.setBusy(btn, false);
    }
    GIKI.closeMdl("dec-mdl");
    GIKI.toast("Report " + r.status, "ok");
    var s = r.report.subject;
    if (r.status === "upheld" && s.repeat_offender && s.status === "active") await suspendOffender(s.id, s.name);
    loadReports();
    loadStats();
  }

  async function suspendOffender(id, name) {
    if (!(await GIKI.confirm("Suspend " + name + "?", "This account has 3 or more upheld reports within 180 days. They are signed out, can't sign in, and their listings are hidden.", "Suspend", true))) return;
    try {
      await GIKI.api("POST", "/admin/users/" + id + "/suspend");
      GIKI.toast(name + " was suspended", "ok");
    } catch (err) { GIKI.fail(err); }
  }

  // ---------------------------------------------------------------- listings

  function loadListings() {
    var p = new URLSearchParams({ q: $("lst-q").value.trim(), state: $("lst-state").value });
    fill("lst-body", "/admin/listings?" + p.toString(), "listings", "No listings found.", function (l) {
      var acts = l.is_owner ? '<span class="muted" style="font-size:.75rem;">Yours: another moderator decides</span>' :
        l.state === "removed" ? '<button class="btn btn-ok btn-sm" data-restore="' + l.id + '">Restore</button>' :
          '<button class="btn btn-gh btn-sm" style="color:var(--er);" data-remove="' + l.id + '" data-title="' + esc(l.title) + '">Hide</button>';
      return "<tr>" +
        '<td><a href="listing-detail.html?id=' + l.id + '" style="color:var(--pr);font-weight:600;">' + esc(l.title) + "</a>" +
          '<div class="muted" style="font-size:.74rem;">' + esc(l.category) + (l.removed_reason ? ' &middot; <span style="color:var(--er);">' + esc(l.removed_reason) + "</span>" : "") + "</div></td>" +
        '<td><a href="profile.html?id=' + l.seller.id + '">' + esc(l.seller.name) + "</a></td>" +
        "<td>" + esc(GIKI.price(l.price)) + "</td>" +
        "<td>" + (STATE_BADGE[l.state] || esc(l.state)) + "</td>" +
        "<td>" + esc(GIKI.fmtDate(l.created_at)) + "</td>" +
        '<td><div class="acts">' + acts + "</div></td></tr>";
    });
  }

  function hideListing(btn) {
    ask({ title: "Hide Listing", text: "“" + btn.getAttribute("data-title") + "” will be hidden from everyone except its seller. You can restore it later.",
      label: "Reason (shown to the seller)", max: 200, button: "Hide", danger: true }, async function (reason) {
      await GIKI.api("POST", "/admin/listings/" + btn.getAttribute("data-remove") + "/remove", { reason: reason });
      GIKI.toast("Listing hidden", "ok");
      loadListings();
      loadStats();
    });
  }

  async function restoreListing(id) {
    try {
      await GIKI.api("POST", "/admin/listings/" + id + "/restore");
      GIKI.toast("Listing restored", "ok");
      loadListings();
      loadStats();
    } catch (err) { GIKI.fail(err); }
  }

  // ---------------------------------------------------------------- users

  function loadUsers() {
    fill("user-body", "/admin/users?q=" + encodeURIComponent($("user-q").value.trim()), "users", "No users found.", function (u) {
      var self = u.id === me.id;
      var role = self ? "Admin (you)" : '<select class="fc" style="width:auto;padding:.2rem .4rem;font-size:.78rem;" data-role="' + u.id + '" data-was="' + u.role + '" aria-label="Role of ' + esc(u.name) + '">' +
        [["user", "User"], ["moderator", "Moderator"], ["admin", "Admin"]].map(function (r) {
          return '<option value="' + r[0] + '"' + (r[0] === u.role ? " selected" : "") + ">" + r[1] + "</option>";
        }).join("") + "</select>";
      var acts = self ? "" : u.status === "active" ?
        '<button class="btn btn-gh btn-sm" style="color:var(--er);" data-status="suspended" data-user="' + u.id + '">Suspend</button>' :
        '<button class="btn btn-ok btn-sm" data-status="active" data-user="' + u.id + '">Reactivate</button>';
      return "<tr>" +
        '<td><a href="profile.html?id=' + u.id + '" style="font-weight:600;">' + esc(u.name) + '</a><div class="muted" style="font-size:.74rem;">' + esc(u.email) + "</div></td>" +
        "<td>" + esc(u.dept) + " &middot; Y" + esc(u.year) + "</td>" +
        "<td>" + role + "</td>" +
        "<td>" + (u.status === "active" ? '<span class="bdg ba">Active</span>' : '<span class="bdg bs">Suspended</span>') + "</td>" +
        "<td>" + u.active_listings + "</td>" +
        "<td>" + (u.open_reports ? '<strong style="color:var(--er);">' + u.open_reports + "</strong>" : "0") + "</td>" +
        "<td>" + esc(GIKI.fmtDate(u.created_at)) + "</td>" +
        "<td>" + (u.last_login_at ? esc(GIKI.timeAgo(u.last_login_at)) : '<span class="muted">never</span>') + "</td>" +
        '<td><div class="acts">' + acts + "</div></td></tr>";
    });
  }

  async function updateUser(id, body, question) {
    if (await GIKI.confirm(question[0], question[1], question[2], question[3])) {
      try {
        await GIKI.api("PATCH", "/admin/users/" + id, body);
        GIKI.toast("User updated", "ok");
        loadStats();
      } catch (err) { GIKI.fail(err); }
    }
    loadUsers();  // also puts a cancelled role choice back
  }

  function rowName(el) { return el.closest("tr").querySelector("a").textContent; }

  function changeRole(sel) {
    var name = rowName(sel), role = sel.value;
    updateUser(sel.getAttribute("data-role"), { role: role }, {
      admin: ["Make " + name + " an admin?", "Admins manage users, categories and deletion requests, and can read the audit trail.", "Make Admin", false],
      moderator: ["Make " + name + " a moderator?", "Moderators decide reports, hide and restore listings, and can suspend repeat offenders.", "Make Moderator", false],
      user: ["Remove " + name + "'s " + sel.getAttribute("data-was") + " rights?", "They become a normal user.", "Remove Rights", true],
    }[role]);
  }

  function changeStatus(btn) {
    var name = rowName(btn), status = btn.getAttribute("data-status");
    updateUser(btn.getAttribute("data-user"), { status: status }, status === "suspended" ?
      ["Suspend " + name + "?", "They are signed out immediately, can't sign in, and their listings are hidden until reactivated.", "Suspend", true] :
      ["Reactivate " + name + "?", "They can sign in again and their listings become visible.", "Reactivate", false]);
  }

  // ---------------------------------------------------------------- categories

  function loadCategories() {
    fill("cat-body", "/admin/categories", "categories", "No categories.", function (c) {
      return "<tr><td>" + esc(c.icon) + " <strong>" + esc(c.name) + "</strong></td><td>" + c.listings + "</td>" +
        "<td>" + (c.active ? '<span class="bdg ba">Active</span>' : '<span class="bdg bu">Inactive</span>') + "</td>" +
        '<td><div class="acts"><button class="btn btn-gh btn-sm" data-cat-rename="' + c.id + '" data-name="' + esc(c.name) + '">Rename</button>' +
        '<button class="btn btn-gh btn-sm" data-cat-active="' + c.id + '" data-to="' + !c.active + '">' + (c.active ? "Deactivate" : "Activate") + "</button></div></td></tr>";
    });
  }

  async function addCategory(e) {
    e.preventDefault();
    var body = { name: $("cat-name").value.trim() };
    if ($("cat-icon").value.trim()) body.icon = $("cat-icon").value.trim();
    try {
      await GIKI.api("POST", "/admin/categories", body);
      $("catform").reset();
      GIKI.toast("Category added", "ok");
      loadCategories();
    } catch (err) { GIKI.fail(err); }
  }

  function renameCategory(btn) {
    ask({ title: "Rename Category", text: "Listings in this category move to the new name.", label: "Name", value: btn.getAttribute("data-name"),
      max: 30, button: "Rename" }, async function (name) {
      await GIKI.api("PATCH", "/admin/categories/" + btn.getAttribute("data-cat-rename"), { name: name });
      GIKI.toast("Category renamed", "ok");
      loadCategories();
    });
  }

  async function setCategoryActive(btn) {
    try {
      await GIKI.api("PATCH", "/admin/categories/" + btn.getAttribute("data-cat-active"), { active: btn.getAttribute("data-to") === "true" });
      loadCategories();
    } catch (err) { GIKI.fail(err); }
  }

  // ---------------------------------------------------------------- deletion requests

  function loadDeletions() {
    fill("del-body", "/admin/deletion-requests", "requests", "No deletion requests.", function (d) {
      var overdue = d.state === "pending" && new Date(d.due_at) < new Date();
      return "<tr><td><strong>" + esc(d.reference) + "</strong></td>" +
        "<td>" + esc(d.user.name) + (d.user.email ? '<div class="muted" style="font-size:.74rem;">' + esc(d.user.email) + "</div>" : "") + "</td>" +
        "<td>" + esc(GIKI.fmtDate(d.submitted_at)) + "</td>" +
        "<td>" + (d.state === "pending" ? (overdue ? '<strong style="color:var(--er);">' + esc(GIKI.fmtDate(d.due_at)) + " (overdue)</strong>" : esc(GIKI.fmtDate(d.due_at))) : "") + "</td>" +
        "<td>" + (d.state === "completed" ?
          '<span class="bdg bu">Completed</span><div class="muted" style="font-size:.74rem;">' + esc(d.completed_by || "") + ", " + esc(GIKI.fmtDate(d.completed_at)) + "</div>" :
          d.is_me ? '<span class="muted" style="font-size:.75rem;">Your own: another admin has to complete it</span>' :
            '<button class="btn btn-er btn-sm" data-complete="' + d.id + '" data-name="' + esc(d.user.name) + '" data-listings="' + d.listings + '">Delete account</button>') + "</td></tr>";
    });
  }

  async function completeDeletion(btn) {
    var n = Number(btn.getAttribute("data-listings"));
    if (!(await GIKI.confirm("Delete " + btn.getAttribute("data-name") + "'s account?",
        "Their profile, contact details and " + n + " listing" + (n !== 1 ? "s" : "") + " are permanently removed, and what stays is shown as “Deleted user”. This can't be undone.", "Delete Account", true))) return;
    try {
      await GIKI.api("POST", "/admin/deletion-requests/" + btn.getAttribute("data-complete") + "/complete");
      GIKI.toast("Account deleted", "ok");
      loadDeletions();
      loadStats();
    } catch (err) { GIKI.fail(err); }
  }

  // ---------------------------------------------------------------- audit trail

  var ACTION_TEXT = {
    "auth.login": "Sign-in", "auth.lock": "Sign-in locked", "access.denied": "Opened a restricted page",
    "user.role": "Changed role", "user.suspend": "Suspended user", "user.reactivate": "Reactivated user",
    "listing.hide": "Hid listing", "listing.restore": "Restored listing",
    "report.uphold": "Upheld report", "report.dismiss": "Dismissed report", "report.decide": "Tried to decide report",
    "rating.delete": "Deleted rating", "review.delete": "Deleted review", "wanted.close": "Closed wanted post",
    "auth.password_reset": "Reset password with emailed code",
    "category.create": "Added category", "category.rename": "Renamed category", "category.icon": "Changed category icon",
    "category.deactivate": "Deactivated category", "category.reactivate": "Activated category",
    "deletion.request": "Requested deletion", "account.delete": "Deleted account",
  };
  var OUTCOME_BADGE = { success: "ba", failure: "bs", refused: "bf" };
  var lastEvent = 0;

  async function loadAudit(more) {
    var btn = $("aud-more-btn");
    if (more) GIKI.setBusy(btn, true, "Loading…");
    else rowMsg("aud-body", '<span class="spin"></span>');
    try {
      var p = new URLSearchParams({ area: $("aud-area").value, outcome: $("aud-outcome").value, before: more ? lastEvent : 0 });
      var r = await GIKI.api("GET", "/admin/audit?" + p.toString());
      var rows = r.events.map(function (x) {
        var t = x.target;
        return "<tr><td style=\"white-space:nowrap;\">" + esc(new Date(x.created_at).toLocaleString("en-PK", { dateStyle: "medium", timeStyle: "medium" })) + "</td>" +
          "<td>" + (x.actor ? esc(x.actor.name || "#" + x.actor.id) : '<span class="muted">not signed in</span>') + "</td>" +
          "<td>" + esc(ACTION_TEXT[x.action] || x.action) + "</td>" +
          "<td>" + (t ? esc(t.name || t.type.replace("_", " ")) + (t.id ? ' <span class="muted">#' + t.id + "</span>" : "") : "") + "</td>" +
          '<td><span class="bdg ' + (OUTCOME_BADGE[x.outcome] || "bu") + '">' + esc(x.outcome) + "</span></td>" +
          "<td>" + esc(x.details) + "</td></tr>";
      }).join("");
      if (more) $("aud-body").insertAdjacentHTML("beforeend", rows);
      else if (rows) $("aud-body").innerHTML = rows;
      else rowMsg("aud-body", "No events.");
      if (r.events.length) lastEvent = r.events[r.events.length - 1].id;
      $("aud-more").hidden = !r.has_more;
    } catch (err) {
      if (more) GIKI.fail(err);
      else rowMsg("aud-body", esc(err.message));
    } finally {
      if (more) GIKI.setBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------- boot

  var CLICKS = {
    "data-tab": function (t) { swTab(t.getAttribute("data-tab")); loadStats(); },
    "data-decide": function (t) { openDecision(t.getAttribute("data-decide")); },
    "data-offender": async function (t) {
      await suspendOffender(t.getAttribute("data-offender"), t.getAttribute("data-name"));
      loadReports();
      loadStats();
    },
    "data-remove": hideListing,
    "data-restore": function (t) { restoreListing(t.getAttribute("data-restore")); },
    "data-status": changeStatus,
    "data-cat-rename": renameCategory,
    "data-cat-active": setCategoryActive,
    "data-complete": completeDeletion,
  };

  GIKI.boot().then(function (user) {
    me = user;
    isAdmin = user.role === "admin";
    $("adminwrap").hidden = false;
    if (user.role === "user") {
      $("adminwrap").innerHTML = GIKI.emptyState("&#128274;", "Moderators only", 'You don\'t have access to this page. <a href="index.html" style="color:var(--pr);font-weight:600;">Back to the marketplace</a>');
      return;
    }
    $("pghead").textContent = isAdmin ? "🛡 Admin Dashboard" : "🛡 Moderation";
    $("pgsub").textContent = isAdmin ? "Moderate reports, and manage users, categories and deletion requests." : "Review reports and listings.";
    document.querySelectorAll("[data-admin]").forEach(function (t) { t.hidden = !isAdmin; });
    document.addEventListener("click", function (e) {
      Object.keys(CLICKS).some(function (attr) {
        var t = e.target.closest("[" + attr + "]");
        if (t) CLICKS[attr](t);
        return !!t;
      });
    });
    $("decform").addEventListener("submit", submitDecision);
    $("dec-hide").addEventListener("change", function () { if (this.checked) $("dec-uphold").checked = true; });
    $("dec-dismiss").addEventListener("change", function () { $("dec-hide").checked = false; });
    $("catform").addEventListener("submit", addCategory);
    $("user-body").addEventListener("change", function (e) { if (e.target.hasAttribute("data-role")) changeRole(e.target); });
    $("rep-status").addEventListener("change", loadReports);
    $("user-q").addEventListener("input", GIKI.debounce(loadUsers, 300));
    $("lst-q").addEventListener("input", GIKI.debounce(loadListings, 300));
    $("lst-state").addEventListener("change", loadListings);
    ["aud-area", "aud-outcome"].forEach(function (f) { $(f).addEventListener("change", function () { loadAudit(false); }); });
    $("aud-more-btn").addEventListener("click", function () { loadAudit(true); });
    loadStats();
    swTab("reports");
  }).catch(GIKI.fail);
})();
