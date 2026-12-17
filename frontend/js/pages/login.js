/* Sign-in page: login, registration and "forgot password". */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;

  /** Only follow ?next= to a page on this site (no open redirect). */
  function nextUrl() {
    var next = GIKI.qs("next") || "";
    if (/^\/(?!\/)[^\s\\]*$/.test(next) && next.indexOf("login.html") === -1) return next;
    return "index.html";
  }

  function succeed(title) {
    $("loginform").style.display = "none";
    $("demobox").style.display = "none";
    $("aerr").classList.remove("show");
    $("oktitle").textContent = title;
    $("okbar").style.display = "block";
    requestAnimationFrame(function () { $("progfill").style.width = "100%"; });
    setTimeout(function () { window.location.href = nextUrl(); }, 1200);
  }

  // Already signed in? Skip the form.
  GIKI.api("GET", "/auth/me", undefined, { allow401: true })
    .then(function () { window.location.replace(nextUrl()); })
    .catch(function () { /* not signed in */ });

  GIKI.api("GET", "/meta").then(function (meta) {
    $("rdept").innerHTML = meta.departments.map(function (d) {
      return '<option value="' + esc(d) + '">' + esc(d) + "</option>";
    }).join("");
    $("ryr").innerHTML = meta.years.map(function (y) {
      return '<option value="' + y + '">Year ' + y + "</option>";
    }).join("");
    renderDemoLogins(meta.demo_logins || []);
  }).catch(GIKI.fail);

  // ---------------------------------------------------------------- sign in

  /** "Test Accounts" buttons: only shown when the server runs with demo data. */
  function renderDemoLogins(rows) {
    var box = $("demobox");
    if (!rows.length) return;
    box.innerHTML = "<strong>&#129514; Test Accounts &mdash; click to fill:</strong>" + rows.map(function (r) {
      return '<div class="demo-row" data-email="' + esc(r.email) + '" data-pw="' + esc(r.password) + '"><span>' +
        esc(r.email) + (r.role !== "user" ? ' <em style="font-size:.7rem;color:var(--tx3);">(' + esc(r.role) + ")</em>" : "") +
        '</span><button type="button">Use &rarr;</button></div>';
    }).join("");
    box.style.display = "";
  }

  $("demobox").addEventListener("click", function (e) {
    var row = e.target.closest(".demo-row");
    if (!row) return;
    $("em").value = row.getAttribute("data-email");
    $("pw").value = row.getAttribute("data-pw");
    $("aerr").classList.remove("show");
  });

  $("pwtog").addEventListener("click", function () {
    var p = $("pw"), show = p.type === "password";
    p.type = show ? "text" : "password";
    this.innerHTML = show ? "&#128584;" : "&#128065;";
    this.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });

  var loginMap = { email: ["em", "eerr"], password: ["pw", "perr"] };

  $("loginform").addEventListener("submit", async function (e) {
    e.preventDefault();
    var email = $("em").value.trim(), pw = $("pw").value, ae = $("aerr");
    ae.classList.remove("show");
    $("okmsg").hidden = true;
    var local = {};
    if (!email) local.email = "Email is required.";
    if (!pw) local.password = "Password is required.";
    GIKI.fieldErrors({ fields: local }, loginMap);
    if (local.email || local.password) return;
    var btn = $("loginbtn");
    btn.disabled = true;
    btn.textContent = "Signing in…";
    try {
      await GIKI.api("POST", "/auth/login", { email: email, password: pw, remember: $("remem").checked }, { allow401: true });
      succeed("Signed in!");
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Sign In";
      if (err.data.verification_id) {
        // Right password, but the email was never verified: continue with the code.
        showCodeStep({ verification_id: err.data.verification_id, email: err.data.email });
        openOv("regov");
        return;
      }
      if (!GIKI.fieldErrors(err, loginMap)) {
        ae.textContent = "❌ " + err.message;
        ae.classList.add("show");
      }
      $("pw").value = "";
      $("pw").focus();
    }
  });

  // ---------------------------------------------------------------- register

  var regMap = {
    name: ["rnm", "rnm-e"], email: ["rem", "rem-e"], dept: ["rdept", "rdept-e"], year: ["ryr", "ryr-e"],
    password: ["rpw", "rpw-e"], confirm_password: ["rpw2", "rpw2-e"],
    accept_terms: ["rterms", "rterms-e"],
  };
  function openOv(id) { $(id).classList.add("open"); var f = $(id).querySelector("input"); if (f) setTimeout(function () { f.focus(); }, 50); }
  function closeOv(id) { $(id).classList.remove("open"); }

  $("regbtn").addEventListener("click", function () { showDetailsStep(); openOv("regov"); });
  document.querySelectorAll("[data-reg-close]").forEach(function (b) { b.addEventListener("click", function () { closeOv("regov"); }); });

  $("regform").addEventListener("submit", async function (e) {
    e.preventDefault();
    var body = {
      name: $("rnm").value.trim(),
      email: $("rem").value.trim(),
      dept: $("rdept").value,
      year: Number($("ryr").value),
      password: $("rpw").value,
      confirm_password: $("rpw2").value,
      accept_terms: $("rterms").checked,
    };
    var local = {};
    if (!body.name) local.name = "Please enter your name.";
    if (!body.email) local.email = "Please enter your GIKI email.";
    else if (!/@giki\.edu\.pk$/i.test(body.email)) local.email = "Please use your GIKI email (@giki.edu.pk).";
    if (body.password.length < 8) local.password = "Password must be at least 8 characters.";
    else if (!/[A-Za-z]/.test(body.password) || !/\d/.test(body.password)) local.password = "Password must contain at least one letter and one number.";
    if (body.password !== body.confirm_password) local.confirm_password = "Passwords do not match.";
    if (!body.accept_terms) local.accept_terms = "Please accept the privacy notice and marketplace rules to continue.";
    GIKI.fieldErrors({ fields: local }, regMap);
    if (Object.keys(local).length) return;
    var btn = $("regsubmit");
    GIKI.setBusy(btn, true, "Sending…");
    try {
      showCodeStep(await GIKI.api("POST", "/auth/register", body, { allow401: true }));
    } catch (err) {
      if (!GIKI.fieldErrors(err, regMap)) GIKI.fail(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  });

  // ---------------------------------------------------------------- one-time code

  var verificationId = null, resendTimer = null;
  var codeMap = { code: ["rcode", "rcode-e"] };

  function showDetailsStep() {
    $("regtitle").textContent = "Create Account";
    $("regform").hidden = false;
    $("codeform").hidden = true;
  }

  /** r: the answer to register or resend, or just {verification_id, email} when returning later. */
  function showCodeStep(r) {
    verificationId = r.verification_id;
    $("regtitle").textContent = "Verify Your Email";
    $("regform").hidden = true;
    $("codeform").hidden = false;
    $("codetext").textContent = r.email_sent === undefined ?
      "Enter the code we sent to " + r.email + ", or ask for a new one." :
      "We created a one-time code for " + r.email + ". It expires in " + r.expires_minutes + " minutes.";
    var note = "";
    if (r.dev_code) note = "Dev mode, no email needed. Your code is " + r.dev_code;
    else if (r.email_sent === false) note = "This server can't send email yet. Please ask a marketplace admin for your code.";
    $("codenote").hidden = !note;
    $("codenote").textContent = note;
    $("rcode").value = "";
    GIKI.fieldErrors(null, codeMap);
    startCooldown(r.resend_seconds || 0);
    setTimeout(function () { $("rcode").focus(); }, 60);
  }

  function startCooldown(seconds) {
    var b = $("resendbtn");
    clearInterval(resendTimer);
    function paint() {
      b.disabled = seconds > 0;
      b.textContent = seconds > 0 ? "Send a new code (" + seconds + "s)" : "Send a new code";
      if (seconds-- <= 0) clearInterval(resendTimer);
    }
    paint();
    resendTimer = setInterval(paint, 1000);
  }

  function codeFailed(err) {
    if (err.data.restart) {
      closeOv("regov");
      GIKI.fail(err);
    } else if (!GIKI.fieldErrors(err, codeMap)) {
      GIKI.fail(err);
    }
  }

  $("codeform").addEventListener("submit", async function (e) {
    e.preventDefault();
    var btn = $("codesubmit");
    GIKI.fieldErrors(null, codeMap);
    GIKI.setBusy(btn, true, "Checking…");
    try {
      var r = await GIKI.api("POST", "/auth/verify", { verification_id: verificationId, code: $("rcode").value }, { allow401: true });
      closeOv("regov");
      $("regform").reset();
      $("aerr").classList.remove("show");
      $("okmsg").textContent = "✓ Your email is verified. Sign in to start using the marketplace.";
      $("okmsg").hidden = false;
      $("em").value = r.email;
      $("pw").value = "";
      $("pw").focus();
    } catch (err) {
      codeFailed(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  });

  $("resendbtn").addEventListener("click", async function () {
    this.disabled = true;
    try {
      showCodeStep(await GIKI.api("POST", "/auth/resend", { verification_id: verificationId }, { allow401: true }));
      GIKI.toast("A new code is on its way", "ok");
    } catch (err) {
      this.disabled = false;
      codeFailed(err);
    }
  });

  // ---------------------------------------------------------------- forgot password

  $("forgotlnk").addEventListener("click", function (e) {
    e.preventDefault();
    $("fpem").value = $("em").value.trim();
    $("fpdone").hidden = true;
    openOv("fpov");
  });
  document.querySelectorAll("[data-fp-close]").forEach(function (b) { b.addEventListener("click", function () { closeOv("fpov"); }); });

  $("fpform").addEventListener("submit", async function (e) {
    e.preventDefault();
    var email = $("fpem").value.trim(), map = { email: ["fpem", "fpem-e"] };
    if (!email) { GIKI.fieldErrors({ fields: { email: "Please enter your GIKI email." } }, map); return; }
    GIKI.fieldErrors(null, map);
    var btn = $("fpsubmit");
    GIKI.setBusy(btn, true, "Sending…");
    try {
      var r = await GIKI.api("POST", "/auth/forgot", { email: email }, { allow401: true });
      var box = $("fpdone");
      box.textContent = r.message;
      if (r.dev_reset_url) {
        // Development only: there is no mail server, so show the link directly.
        var a = document.createElement("a");
        a.href = r.dev_reset_url;
        a.textContent = "Open reset link (dev mode)";
        a.style.cssText = "display:block;margin-top:.45rem;font-weight:600;color:var(--pr);text-decoration:underline;";
        box.appendChild(a);
      }
      box.hidden = false;
    } catch (err) {
      if (!GIKI.fieldErrors(err, map)) GIKI.fail(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closeOv("regov"); closeOv("fpov"); }
  });
})();
