/* Clear-out sales: all current ones, or one sale (clear-outs.html?id=N), plus create and edit. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var id = parseInt(GIKI.qs("id"), 10) || null;
  var sale = null;       // the sale on this page; null on the overview
  var map = { tag: ["f-tag", "f-tag-e"], pickup_start: ["f-start", "f-start-e"], pickup_end: ["f-end", "f-end-e"],
    listing_ids: [null, "f-pick-e"] };

  function items(n) { return n + " item" + (n !== 1 ? "s" : "") + " available"; }

  function box(s) {
    var note = !s.is_owner ? "" : s.ended ? '<span class="bdg bu">Ended</span>' :
      !s.item_count ? '<span class="bdg bf">Nothing left, so it\'s hidden</span>' : '<span class="bdg ba">Live</span>';
    return '<div class="card box lc" data-href="clear-outs.html?id=' + s.id + '" tabindex="0" role="link">' +
      "<h3>&#129529; " + esc(s.tag) + "</h3>" +
      "<p>&#128197; Pickup " + esc(GIKI.pickupText(s)) + "</p>" +
      "<p>" + esc(items(s.item_count)) + (s.is_owner ? "" : ' &middot; by <a class="who" href="profile.html?id=' + s.seller.id + '">' + esc(s.seller.name) + "</a>") + "</p>" +
      (note ? '<p style="margin-top:.45rem;">' + note + "</p>" : "") + "</div>";
  }

  async function loadList() {
    $("list-view").hidden = false;
    var r = await GIKI.api("GET", "/clear-outs");
    $("sales").innerHTML = r.sales.length ? r.sales.map(box).join("") :
      GIKI.emptyState("&#129529;", "No clear-out sales right now", "When a student is clearing out their room, it shows up here.");
    $("mine-wrap").hidden = !r.mine.length;
    $("mine").innerHTML = r.mine.map(box).join("");
  }

  function renderSale() {
    document.title = sale.tag + " — GIKI Marketplace";
    $("sale-view").hidden = false;
    $("sale-tag").textContent = "🧹 " + sale.tag;
    $("sale-info").innerHTML = "Pickup " + esc(GIKI.pickupText(sale)) + (sale.ended ? " (over)" : "") + ' &middot; by <a href="profile.html?id=' +
      sale.seller.id + '" style="color:var(--pr);font-weight:600;">' + esc(sale.seller.name) + "</a> &middot; " + esc(items(sale.item_count));
    $("sale-acts").hidden = !sale.is_owner;
    $("sale-grid").innerHTML = sale.listings.length ? sale.listings.map(function (l) { return GIKI.listingCard(l); }).join("") :
      GIKI.emptyState("&#128230;", "No listings left in this sale", sale.is_owner ? "Use Edit to add more of your listings." : "Everything is gone.");
  }

  async function loadSale() {
    try {
      sale = (await GIKI.api("GET", "/clear-outs/" + id)).sale;
      renderSale();
    } catch (err) {
      if (err.status !== 404) throw err;
      document.querySelector(".wrap").innerHTML = GIKI.emptyState("&#129529;", "Clear-out sale not found",
        'It may have ended. <a href="clear-outs.html" style="color:var(--pr);font-weight:600;">See all clear-out sales</a>');
    }
  }

  // ---------------------------------------------------------------- create & edit

  function localDay(offset) {
    var d = new Date();
    d.setDate(d.getDate() + offset);
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  async function openForm() {
    GIKI.fieldErrors(null, map);
    $("sale-title").textContent = sale ? "Edit Clear-out Sale" : "New Clear-out Sale";
    $("f-tag").value = sale ? sale.tag : "";
    $("f-start").value = sale ? sale.pickup_start : localDay(0);
    $("f-end").value = sale ? sale.pickup_end : localDay(7);
    $("f-pick").innerHTML = '<div style="padding:1rem;text-align:center;"><span class="spin"></span></div>';
    GIKI.openMdl("sale-mdl");
    try {
      var all = (await GIKI.api("GET", "/users/" + GIKI.user.id + "/listings")).listings;
      var inSale = function (l) { return !!sale && !!l.clear_out && l.clear_out.id === sale.id; };
      var usable = all.filter(function (l) { return l.state === "active" || l.state === "reserved" || inSale(l); });
      $("f-pick").innerHTML = usable.length ? usable.map(function (l) {
        var where = l.clear_out && !inSale(l) ? ' <span class="muted">(moves from “' + esc(l.clear_out.tag) + "”)</span>" : "";
        return '<label><input type="checkbox" value="' + l.id + '"' + (inSale(l) ? " checked" : "") + "> <span>" + esc(l.title) + where +
          '</span><span class="pp">' + esc(l.state === "active" ? GIKI.price(l.price) : l.state) + "</span></label>";
      }).join("") : '<p style="padding:1rem;font-size:.83rem;color:var(--tx2);">You have no listings for sale yet. <a href="create-listing.html" style="color:var(--pr);font-weight:600;">List an item first</a></p>';
    } catch (err) {
      GIKI.closeMdl("sale-mdl");
      GIKI.fail(err);
    }
  }

  async function save(e) {
    e.preventDefault();
    var body = {
      tag: $("f-tag").value.trim(), pickup_start: $("f-start").value, pickup_end: $("f-end").value,
      listing_ids: Array.prototype.map.call(document.querySelectorAll("#f-pick input:checked"), function (c) { return Number(c.value); }),
    };
    var btn = $("f-save");
    GIKI.setBusy(btn, true, "Saving…");
    try {
      var r = await GIKI.api(sale ? "PUT" : "POST", "/clear-outs" + (sale ? "/" + sale.id : ""), body);
      GIKI.closeMdl("sale-mdl");
      if (!sale) { window.location.href = "clear-outs.html?id=" + r.sale.id; return; }
      sale = r.sale;
      renderSale();
      GIKI.toast("Clear-out sale saved", "ok");
    } catch (err) {
      if (!GIKI.fieldErrors(err, map)) GIKI.fail(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  }

  GIKI.boot({ active: "clear-outs.html" }).then(function () {
    $("newbtn").addEventListener("click", openForm);
    $("editbtn").addEventListener("click", openForm);
    $("saleform").addEventListener("submit", save);
    $("saleform").addEventListener("input", function () { GIKI.fieldErrors(null, map); });
    $("endbtn").addEventListener("click", async function () {
      if (!(await GIKI.confirm("End this clear-out sale?", "The tag and pickup period are removed. Your listings stay on the marketplace.", "End Sale", true))) return;
      try {
        await GIKI.api("DELETE", "/clear-outs/" + sale.id);
        window.location.href = "clear-outs.html";
      } catch (err) { GIKI.fail(err); }
    });
    return id ? loadSale() : loadList();
  }).catch(GIKI.fail);
})();
