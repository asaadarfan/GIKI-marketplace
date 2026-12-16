/* Admin dashboard: stats, report queue, user management, listing moderation. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var me = null;
  var removeTarget = null;

  var STATE_BADGE = {
    active: '<span class="bdg ba">Active</span>', sold: '<span class="bdg bs">Sold</span>',
    expired: '<span class="bdg bf">Expired</span>', removed: '<span class="bdg bs">Removed</span>',
  };

  function rowMsg(tbody, cols, html) {
    $(tbody).innerHTML = '<tr><td colspan="' + cols + '" style="text-align:center;color:var(--tx3);padding:1.6rem;">' + html + "</td></tr>";
  }

  function swTab(name) {
    ["reports", "users", "listings"].forEach(function (t) {
      $("tab-" + t).classList.toggle("on", t === name);
      $("p-" + t).classList.toggle("on", t === name);
    });
    if (name === "reports") loadReports();
    if (name === "users") loadUsers();
    if (name === "listings") loadListings();
  }

  async function loadStats() {
    try {
      var s = await GIKI.api("GET", "/admin/stats");
      var items = [
        ["Users", s.users], ["Suspended", s.suspended_users], ["Active listings", s.active_listings],
        ["Sold", s.sold_listings], ["Removed", s.removed_listings], ["Open reports", s.open_reports],
        ["Conversations", s.conversations], ["Reviews", s.reviews],
      ];
      $("stats").innerHTML = items.map(function (i) {
        return '<div class="card stat"><div class="sv">' + Number(i[1]).toLocaleString() + '</div><div class="sl">' + esc(i[0]) + "</div></div>";
      }).join("");
    } catch (err) { GIKI.fail(err); }
  }

  // ---------------------------------------------------------------- reports

  async function loadReports() {
    rowMsg("rep-body", 6, '<span class="spin"></span>');
    try {
      var r = await GIKI.api("GET", "/admin/reports?status=" + encodeURIComponent($("rep-status").value));
      if (!r.reports.length) { rowMsg("rep-body", 6, "No reports here. &#127881;"); return; }
      $("rep-body").innerHTML = r.reports.map(function (x) {
        var acts = x.status === "open" ?
          '<div class="acts">' +
            (x.listing.status !== "removed" ? '<button class="btn btn-er btn-sm" data-rep="' + x.id + '" data-do="remove">Remove listing</button>' : "") +
            '<button class="btn btn-gh btn-sm" data-rep="' + x.id + '" data-do="resolve">Resolve</button>' +
            '<button class="btn btn-gh btn-sm" data-rep="' + x.id + '" data-do="dismiss">Dismiss</button></div>' :
          '<span class="muted" style="font-size:.75rem;">' + esc(x.status) + (x.resolver_name ? " by " + esc(x.resolver_name) : "") +
          (x.resolution_note ? "<br>" + esc(x.resolution_note) : "") + "</span>";
        return "<tr>" +
          "<td>" + esc(GIKI.timeAgo(x.created_at)) + "</td>" +
          '<td><a href="listing-detail.html?id=' + x.listing.id + '" style="color:var(--pr);font-weight:600;">' + esc(x.listing.title) + "</a>" +
            '<div class="muted" style="font-size:.74rem;">by <a href="profile.html?id=' + x.seller.id + '">' + esc(x.seller.name) + "</a>" +
            (x.listing.status === "removed" ? ' &middot; <span style="color:var(--er);">removed</span>' : "") + "</div></td>" +
          "<td><strong>" + esc(x.reason) + "</strong>" + (x.details ? '<div style="font-size:.76rem;color:var(--tx2);white-space:pre-wrap;">' + esc(x.details) + "</div>" : "") + "</td>" +
          "<td>" + esc(x.reporter.name) + (x.reporter.email ? '<div class="muted" style="font-size:.72rem;">' + esc(x.reporter.email) + "</div>" : "") + "</td>" +
          "<td>" + esc(x.status) + "</td>" +
          "<td>" + acts + "</td></tr>";
      }).join("");
    } catch (err) {
      rowMsg("rep-body", 6, esc(err.message));
    }
  }

  async function handleReport(btn) {
    var id = btn.getAttribute("data-rep"), what = btn.getAttribute("data-do");
    var body = what === "dismiss" ? { action: "dismiss" } : { action: "resolve", remove_listing: what === "remove" };
    var label = { remove: "Remove the reported listing?", resolve: "Mark report as resolved?", dismiss: "Dismiss this report?" }[what];
    var text = { remove: "The listing will be hidden from everyone and the seller will see it was removed. All open reports on it are resolved.",
      resolve: "Use this when the issue was handled without removing the listing.", dismiss: "Use this when the report isn't valid." }[what];
    if (!(await GIKI.confirm(label, text, what === "remove" ? "Remove" : "Confirm", what === "remove"))) return;
    try {
      await GIKI.api("POST", "/admin/reports/" + id, body);
      GIKI.toast("Report " + (what === "dismiss" ? "dismissed" : "resolved"), "ok");
      loadReports();
      loadStats();
    } catch (err) { GIKI.fail(err); }
  }

  // ---------------------------------------------------------------- users

  async function loadUsers() {
    rowMsg("user-body", 9, '<span class="spin"></span>');
    try {
      var r = await GIKI.api("GET", "/admin/users?q=" + encodeURIComponent($("user-q").value.trim()));
      if (!r.users.length) { rowMsg("user-body", 9, "No users found."); return; }
      $("user-body").innerHTML = r.users.map(function (u) {
        var self = u.id === me.id;
        var acts = self ? '<span class="muted" style="font-size:.75rem;">This is you</span>' :
          '<div class="acts">' +
            (u.status === "active" ?
              '<button class="btn btn-gh btn-sm" style="color:var(--er);" data-user="' + u.id + '" data-set="status" data-val="suspended">Suspend</button>' :
              '<button class="btn btn-ok btn-sm" data-user="' + u.id + '" data-set="status" data-val="active">Reactivate</button>') +
            (u.role === "admin" ?
              '<button class="btn btn-gh btn-sm" data-user="' + u.id + '" data-set="role" data-val="user">Remove admin</button>' :
              '<button class="btn btn-gh btn-sm" data-user="' + u.id + '" data-set="role" data-val="admin">Make admin</button>') +
          "</div>";
        return "<tr>" +
          '<td><a href="profile.html?id=' + u.id + '" style="font-weight:600;">' + esc(u.name) + '</a><div class="muted" style="font-size:.74rem;">' + esc(u.email) + "</div></td>" +
          "<td>" + esc(u.dept) + " &middot; Y" + esc(u.year) + "</td>" +
          "<td>" + (u.role === "admin" ? '<span class="bdg bp">Admin</span>' : "User") + "</td>" +
          "<td>" + (u.status === "active" ? '<span class="bdg ba">Active</span>' : '<span class="bdg bs">Suspended</span>') + "</td>" +
          "<td>" + u.active_listings + "</td>" +
          "<td>" + (u.open_reports ? '<strong style="color:var(--er);">' + u.open_reports + "</strong>" : "0") + "</td>" +
          "<td>" + esc(GIKI.fmtDate(u.created_at)) + "</td>" +
          "<td>" + (u.last_login_at ? esc(GIKI.timeAgo(u.last_login_at)) : '<span class="muted">never</span>') + "</td>" +
          "<td>" + acts + "</td></tr>";
      }).join("");
    } catch (err) {
      rowMsg("user-body", 9, esc(err.message));
    }
  }

  async function updateUser(btn) {
    var id = btn.getAttribute("data-user"), field = btn.getAttribute("data-set"), val = btn.getAttribute("data-val");
    var name = btn.closest("tr").querySelector("a").textContent;
    var msgs = {
      "status:suspended": ["Suspend " + name + "?", "They are signed out immediately, can't sign in, and their listings are hidden until reactivated.", "Suspend", true],
      "status:active": ["Reactivate " + name + "?", "They can sign in again and their listings become visible.", "Reactivate", false],
      "role:admin": ["Make " + name + " an admin?", "Admins can suspend users and remove listings.", "Make Admin", false],
      "role:user": ["Remove admin rights from " + name + "?", "", "Remove Admin", true],
    }[field + ":" + val];
    if (!(await GIKI.confirm(msgs[0], msgs[1], msgs[2], msgs[3]))) return;
    var body = {};
    body[field] = val;
    try {
      await GIKI.api("PATCH", "/admin/users/" + id, body);
      GIKI.toast("User updated", "ok");
      loadUsers();
      loadStats();
    } catch (err) { GIKI.fail(err); }
  }

  // ---------------------------------------------------------------- listings

  async function loadListings() {
    rowMsg("lst-body", 6, '<span class="spin"></span>');
    try {
      var p = new URLSearchParams({ q: $("lst-q").value.trim(), state: $("lst-state").value });
      var r = await GIKI.api("GET", "/admin/listings?" + p.toString());
      if (!r.listings.length) { rowMsg("lst-body", 6, "No listings found."); return; }
      $("lst-body").innerHTML = r.listings.map(function (l) {
        var acts = l.state === "removed" ?
          '<button class="btn btn-ok btn-sm" data-restore="' + l.id + '">Restore</button>' :
          '<button class="btn btn-gh btn-sm" style="color:var(--er);" data-remove="' + l.id + '" data-title="' + esc(l.title) + '">Remove</button>';
        return "<tr>" +
          '<td><a href="listing-detail.html?id=' + l.id + '" style="color:var(--pr);font-weight:600;">' + esc(l.title) + "</a>" +
            '<div class="muted" style="font-size:.74rem;">' + esc(l.category) + (l.removed_reason ? ' &middot; <span style="color:var(--er);">' + esc(l.removed_reason) + "</span>" : "") + "</div></td>" +
          '<td><a href="profile.html?id=' + l.seller.id + '">' + esc(l.seller.name) + "</a></td>" +
          "<td>" + esc(GIKI.price(l.price)) + "</td>" +
          "<td>" + (STATE_BADGE[l.state] || esc(l.state)) + "</td>" +
          "<td>" + esc(GIKI.fmtDate(l.created_at)) + "</td>" +
          '<td><div class="acts">' + acts + "</div></td></tr>";
      }).join("");
    } catch (err) {
      rowMsg("lst-body", 6, esc(err.message));
    }
  }

  async function submitRemove() {
    var map = { reason: ["rm-reason", "rm-reason-e"] };
    var reason = $("rm-reason").value.trim();
    if (reason.length < 3) { GIKI.fieldErrors({ fields: { reason: "Please give a reason (at least 3 characters)." } }, map); return; }
    var btn = $("rm-submit");
    GIKI.setBusy(btn, true, "Removing…");
    try {
      await GIKI.api("POST", "/admin/listings/" + removeTarget + "/remove", { reason: reason });
      GIKI.closeMdl("rm-mdl");
      GIKI.toast("Listing removed", "ok");
      loadListings();
      loadStats();
    } catch (err) {
      if (!GIKI.fieldErrors(err, map)) GIKI.fail(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------- boot

  GIKI.boot().then(function (user) {
    me = user;
    if (user.role !== "admin") {
      $("adminwrap").innerHTML = GIKI.emptyState("&#128274;", "Admins only", 'You don\'t have access to this page. <a href="index.html" style="color:var(--pr);font-weight:600;">Back to the marketplace</a>');
      return;
    }
    document.addEventListener("click", function (e) {
      var t = e.target.closest("[data-tab],[data-rep],[data-user],[data-remove],[data-restore]");
      if (!t) return;
      if (t.hasAttribute("data-tab")) swTab(t.getAttribute("data-tab"));
      else if (t.hasAttribute("data-rep")) handleReport(t);
      else if (t.hasAttribute("data-user")) updateUser(t);
      else if (t.hasAttribute("data-remove")) {
        removeTarget = t.getAttribute("data-remove");
        $("rm-text").textContent = "Remove “" + t.getAttribute("data-title") + "” from the marketplace?";
        $("rm-reason").value = "";
        GIKI.fieldErrors(null, { reason: ["rm-reason", "rm-reason-e"] });
        GIKI.openMdl("rm-mdl");
      } else if (t.hasAttribute("data-restore")) {
        GIKI.api("POST", "/admin/listings/" + t.getAttribute("data-restore") + "/restore")
          .then(function () { GIKI.toast("Listing restored", "ok"); loadListings(); loadStats(); })
          .catch(GIKI.fail);
      }
    });
    $("rm-submit").addEventListener("click", submitRemove);
    $("rep-status").addEventListener("change", loadReports);
    $("user-q").addEventListener("input", GIKI.debounce(loadUsers, 300));
    $("lst-q").addEventListener("input", GIKI.debounce(loadListings, 300));
    $("lst-state").addEventListener("change", loadListings);
    loadStats();
    loadReports();
  }).catch(GIKI.fail);
})();
