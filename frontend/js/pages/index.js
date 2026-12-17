/* Home page: browse, search, filter by category, sort, paginate. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var state = { cat: "All", q: "", sort: "newest", available: false, page: 1 };
  var listings = [];
  var requestSeq = 0;

  function syncUrl() {
    var p = new URLSearchParams();
    if (state.q) p.set("q", state.q);
    if (state.cat !== "All") p.set("cat", state.cat);
    if (state.sort !== "newest") p.set("sort", state.sort);
    if (state.available) p.set("available", "1");
    var qs = p.toString();
    history.replaceState(null, "", "index.html" + (qs ? "?" + qs : ""));
  }

  function renderCats() {
    var cats = ["All"].concat(GIKI.meta.categories);
    var icons = Object.assign({ All: "🛍" }, GIKI.meta.category_icons);
    $("catbar").innerHTML = cats.map(function (c) {
      return '<button class="pill' + (c === state.cat ? " on" : "") + '" data-cat="' + esc(c) + '" aria-pressed="' +
        (c === state.cat) + '">' + esc(icons[c] || "") + " " + esc(c) + "</button>";
    }).join("");
  }

  function renderQueryChip() {
    $("qchip").hidden = !state.q;
    $("qtext").textContent = state.q;
  }

  async function load(append) {
    var seq = ++requestSeq;
    if (!append) {
      state.page = 1;
      $("grid").innerHTML = '<div class="loading"><span class="spin"></span></div>';
    }
    var p = new URLSearchParams({ sort: state.sort, page: String(state.page), per_page: "24" });
    if (state.cat !== "All") p.set("category", state.cat);
    if (state.q) p.set("q", state.q);
    if (state.available) p.set("available", "1");
    var btn = $("moreBtn");
    if (append) GIKI.setBusy(btn, true, "Loading…");
    try {
      var r = await GIKI.api("GET", "/listings?" + p.toString());
      if (seq !== requestSeq) return; // a newer search superseded this one
      if (append) {
        // Skip duplicates if new items shifted the pages while browsing.
        var seen = {};
        listings.forEach(function (l) { seen[l.id] = true; });
        listings = listings.concat(r.listings.filter(function (l) { return !seen[l.id]; }));
      } else {
        listings = r.listings;
      }
      $("rescnt").textContent = r.total + " listing" + (r.total !== 1 ? "s" : "");
      $("moreWrap").hidden = !r.has_more;
      if (!listings.length) {
        $("grid").innerHTML = state.q ?
          GIKI.emptyState("&#128269;", "No listings found for “" + state.q + "”",
            'Nobody is selling this right now.<br><a class="btn btn-pr btn-sm" style="margin-top:.7rem;" href="wanted.html?title=' +
            encodeURIComponent(state.q) + '">Post a wanted request</a>') :
          GIKI.emptyState("&#128269;", "No listings found",
          state.cat !== "All" || state.available ? "Try a different category or clear the filters." :
            'Nothing for sale yet. <a href="create-listing.html" style="color:var(--pr);font-weight:600;">List the first item</a>!');
        return;
      }
      $("grid").innerHTML = listings.map(function (l) { return GIKI.listingCard(l); }).join("");
    } catch (err) {
      if (seq !== requestSeq) return;
      if (!append) $("grid").innerHTML = GIKI.emptyState("&#9888;", "Couldn't load listings", esc(err.message));
      GIKI.fail(err);
    } finally {
      if (append) GIKI.setBusy(btn, false);
    }
  }

  function refresh() {
    syncUrl();
    renderQueryChip();
    load(false);
  }

  GIKI.boot({ active: "index.html" }).then(function (user) {
    GIKI.api("GET", "/clear-outs").then(function (r) {
      $("co-count").textContent = r.sales.length;
      $("co-count").hidden = !r.sales.length;
    }).catch(function () { /* the link works without the number */ });
    $("hello").textContent = "Welcome, " + user.name.split(" ")[0];
    var qp = new URLSearchParams(window.location.search);
    state.q = (qp.get("q") || "").trim().slice(0, 100);
    var cat = qp.get("cat");
    if (cat && GIKI.meta.categories.indexOf(cat) !== -1) state.cat = cat;
    if (["newest", "price_asc", "price_desc"].indexOf(qp.get("sort")) !== -1) state.sort = qp.get("sort");
    state.available = qp.get("available") === "1";

    $("navq").value = state.q;
    $("sortsel").value = state.sort;
    $("availonly").checked = state.available;
    renderCats();
    refresh();

    $("catbar").addEventListener("click", function (e) {
      var pill = e.target.closest("[data-cat]");
      if (!pill) return;
      state.cat = pill.getAttribute("data-cat");
      if (state.cat === "All") {
        // "All" resets the view, as in the original prototype.
        state.q = "";
        state.sort = "newest";
        $("navq").value = "";
        $("sortsel").value = "newest";
      }
      renderCats();
      refresh();
    });
    $("navq").addEventListener("input", GIKI.debounce(function () {
      state.q = $("navq").value.trim().slice(0, 100);
      refresh();
    }, 250));
    $("qclear").addEventListener("click", function () {
      state.q = "";
      $("navq").value = "";
      refresh();
    });
    $("sortsel").addEventListener("change", function () { state.sort = $("sortsel").value; refresh(); });
    $("availonly").addEventListener("change", function () { state.available = $("availonly").checked; refresh(); });
    $("moreBtn").addEventListener("click", function () { state.page += 1; load(true); });
  }).catch(GIKI.fail);
})();
