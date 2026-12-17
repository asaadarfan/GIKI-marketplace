/* Account settings: profile, phone visibility, password, sessions, deletion request. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;

  function fillProfile(u) {
    $("s-email").value = u.email;
    $("s-name").value = u.name;
    $("s-dept").value = u.dept;
    $("s-year").value = String(u.year);
    $("s-bio").value = u.bio || "";
    $("s-bio-c").textContent = $("s-bio").value.length;
    $("s-phone").value = u.phone;
    $("s-phone-vis").checked = u.phone_visible;
    syncPhone();
  }

  function syncPhone() {
    var empty = !$("s-phone").value.trim();
    if (empty) $("s-phone-vis").checked = false;
    $("s-phone-vis").disabled = empty;
  }

  function showDeletion(request) {
    $("del-pending").hidden = !request;
    $("del-new").hidden = !!request;
    if (request) {
      $("del-ref").textContent = request.reference;
      $("del-date").textContent = GIKI.fmtDate(request.submitted_at);
    }
  }

  GIKI.boot().then(function (user) {
    var m = GIKI.meta;
    $("s-dept").innerHTML = m.departments.map(function (d) { return '<option value="' + esc(d) + '">' + esc(d) + "</option>"; }).join("");
    $("s-year").innerHTML = m.years.map(function (y) { return '<option value="' + y + '">Year ' + y + "</option>"; }).join("");
    fillProfile(user);
    showDeletion(user.deletion_request);
    $("s-phone").addEventListener("input", syncPhone);
    $("s-bio").addEventListener("input", function () { $("s-bio-c").textContent = this.value.length; });

    var pMap = { name: ["s-name", "s-name-e"], dept: ["s-dept", "s-dept-e"], year: ["s-year", "s-year-e"], bio: ["s-bio", "s-bio-e"], phone: ["s-phone", "s-phone-e"] };
    $("pform").addEventListener("submit", async function (e) {
      e.preventDefault();
      var body = { name: $("s-name").value.trim(), dept: $("s-dept").value, year: Number($("s-year").value), bio: $("s-bio").value.trim(),
        phone: $("s-phone").value.trim(), phone_visible: $("s-phone-vis").checked };
      if (body.name.length < 2) { GIKI.fieldErrors({ fields: { name: "Please enter your name." } }, pMap); return; }
      GIKI.fieldErrors(null, pMap);
      var btn = $("s-save");
      GIKI.setBusy(btn, true, "Saving…");
      try {
        var r = await GIKI.api("PATCH", "/me", body);
        GIKI.user = r.user;
        fillProfile(r.user);
        GIKI.fillNav(r.user);
        GIKI.toast("Profile saved", "ok");
      } catch (err) {
        if (!GIKI.fieldErrors(err, pMap)) GIKI.fail(err);
      } finally {
        GIKI.setBusy(btn, false);
      }
    });

    var pwMap = { current_password: ["pw-cur", "pw-cur-e"], new_password: ["pw-new", "pw-new-e"], confirm_password: ["pw-new2", "pw-new2-e"] };
    $("pwform").addEventListener("submit", async function (e) {
      e.preventDefault();
      var body = { current_password: $("pw-cur").value, new_password: $("pw-new").value, confirm_password: $("pw-new2").value };
      var local = {};
      if (!body.current_password) local.current_password = "Enter your current password.";
      if (body.new_password.length < 8) local.new_password = "Password must be at least 8 characters.";
      else if (!/[A-Za-z]/.test(body.new_password) || !/\d/.test(body.new_password)) local.new_password = "Password must contain at least one letter and one number.";
      if (body.new_password !== body.confirm_password) local.confirm_password = "Passwords do not match.";
      GIKI.fieldErrors({ fields: local }, pwMap);
      if (Object.keys(local).length) return;
      var btn = $("pw-save");
      GIKI.setBusy(btn, true, "Updating…");
      try {
        await GIKI.api("POST", "/me/password", body);
        $("pwform").reset();
        GIKI.toast("Password updated. Other devices were signed out.", "ok", 4000);
      } catch (err) {
        if (!GIKI.fieldErrors(err, pwMap)) GIKI.fail(err);
      } finally {
        GIKI.setBusy(btn, false);
      }
    });

    $("outothers").addEventListener("click", async function () {
      var btn = this;
      GIKI.setBusy(btn, true, "Signing out…");
      try {
        var r = await GIKI.api("POST", "/me/logout-others");
        GIKI.toast(r.signed_out ? "Signed out of " + r.signed_out + " other session" + (r.signed_out !== 1 ? "s" : "") : "No other sessions were active", "ok");
      } catch (err) {
        GIKI.fail(err);
      } finally {
        GIKI.setBusy(btn, false);
      }
    });

    var dMap = { password: ["del-pw", "del-pw-e"] };
    $("delform").addEventListener("submit", async function (e) {
      e.preventDefault();
      var pw = $("del-pw").value;
      if (!pw) { GIKI.fieldErrors({ fields: { password: "Enter your password to confirm." } }, dMap); return; }
      GIKI.fieldErrors(null, dMap);
      var ok = await GIKI.confirm("Request account deletion?", "An administrator will delete your account, listings and photos. Once that is done it can't be undone.", "Send Request", true);
      if (!ok) return;
      var btn = $("del-btn");
      GIKI.setBusy(btn, true, "Sending…");
      try {
        var r = await GIKI.api("POST", "/me/deletion-request", { password: pw });
        showDeletion(r.deletion_request);
        GIKI.toast("Request sent. Your reference is " + r.deletion_request.reference, "ok", 6000);
      } catch (err) {
        if (!GIKI.fieldErrors(err, dMap)) GIKI.fail(err);
      } finally {
        GIKI.setBusy(btn, false);
      }
    });
  }).catch(GIKI.fail);
})();
