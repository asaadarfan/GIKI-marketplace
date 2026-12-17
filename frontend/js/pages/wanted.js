/* Wanted posts: browse, post, close, and message someone who is looking for an item. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var map = { title: ["w-title", "w-title-e"], max_price: ["w-price", "w-price-e"] };

  function box(p) {
    var staff = GIKI.user.role !== "user", acts = "";
    if (p.status === "open") {
      if (!p.is_mine) acts += '<button class="btn btn-pr btn-sm" data-offer="' + p.id + '">I have this</button>';
      if (p.is_mine || staff) acts += '<button class="btn btn-gh btn-sm" data-close-post="' + p.id + '">' + (p.is_mine ? "Close" : "Close (moderator)") + "</button>";
    }
    return '<div class="card box"><h3>' + esc(p.title) + "</h3>" +
      "<p>" + (p.max_price ? "Up to <strong>" + esc(GIKI.price(p.max_price)) + "</strong>" : "Any price") +
      (p.is_mine && p.status === "closed" ? ' &middot; <span class="bdg bu">Closed</span>' : "") + "</p>" +
      "<p>" + (p.is_mine ? "Posted by you" : '<a class="who" href="profile.html?id=' + p.user.id + '">' + esc(p.user.name) + "</a> &middot; " + esc(GIKI.deptYear(p.user))) +
      " &middot; " + esc(GIKI.timeAgo(p.created_at)) + "</p>" +
      (acts ? '<div class="acts">' + acts + "</div>" : "") + "</div>";
  }

  async function load() {
    var r = await GIKI.api("GET", "/wanted");
    $("posts").innerHTML = r.posts.length ? r.posts.map(box).join("") :
      GIKI.emptyState("&#128270;", "No open wanted posts", "Be the first to post what you need.");
    var closed = r.mine.filter(function (p) { return p.status === "closed"; });
    $("mine-wrap").hidden = !closed.length;
    $("mine").innerHTML = closed.map(box).join("");
  }

  async function post(e) {
    e.preventDefault();
    var body = { title: $("w-title").value.trim(), max_price: $("w-price").value };
    GIKI.fieldErrors(null, map);
    var btn = $("w-save");
    GIKI.setBusy(btn, true, "Posting…");
    try {
      await GIKI.api("POST", "/wanted", body);
      $("wform").reset();
      GIKI.toast("Posted. Students who have it can message you.", "ok", 4000);
      await load();
    } catch (err) {
      if (!GIKI.fieldErrors(err, map)) GIKI.fail(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  }

  async function offer(btn) {
    GIKI.setBusy(btn, true, "Opening chat…");
    try {
      var r = await GIKI.api("POST", "/conversations", { wanted_id: Number(btn.getAttribute("data-offer")) });
      window.location.href = "messages.html?c=" + r.conversation_id;
    } catch (err) {
      GIKI.setBusy(btn, false);
      GIKI.fail(err);
    }
  }

  async function close(btn) {
    if (!(await GIKI.confirm("Close this wanted post?", "Other students won't see it any more. Existing chats stay open.", "Close Post"))) return;
    try {
      await GIKI.api("POST", "/wanted/" + btn.getAttribute("data-close-post") + "/close");
      GIKI.toast("Wanted post closed", "ok");
      await load();
    } catch (err) { GIKI.fail(err); }
  }

  GIKI.boot({ active: "wanted.html" }).then(function () {
    var title = (GIKI.qs("title") || "").slice(0, 80);
    if (title) { $("w-title").value = title; $("w-price").focus(); }
    $("wform").addEventListener("submit", post);
    document.addEventListener("click", function (e) {
      var o = e.target.closest("[data-offer]"), c = e.target.closest("[data-close-post]");
      if (o) offer(o);
      else if (c) close(c);
    });
    return load();
  }).catch(GIKI.fail);
})();
