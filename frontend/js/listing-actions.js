/* What a seller can do with a listing (reserve, release, mark sold, renew, delete), shared by
 * the listing page and the "My Listings" tab.
 *
 * Available -> Reserved or Sold, Reserved -> Available or Sold. Sold is final; an expired
 * listing has to be renewed first. Renewing gives another 30 days from today, and is offered
 * from a week before the listing expires (FR-38). */
(function () {
  "use strict";
  var $ = GIKI.$;

  /** Button labels per state, in display order. */
  var ACTIONS = {
    active: ["reserve", "sold"],
    reserved: ["release", "sold"],
    expired: ["renew"],
    sold: [],
    removed: [],
  };
  var RENEW_FROM_DAYS = 7;
  var LABELS = { reserve: "Reserve", release: "Make Available", sold: "Mark Sold", renew: "Renew", "delete": "Delete" };

  function ensureRenewModal() {
    if ($("renew-mdl")) return;
    document.body.insertAdjacentHTML("beforeend",
      '<div class="mov" id="renew-mdl"><div class="mdl" style="max-width:400px;">' +
      '<div class="mhd"><h3>Renew Listing</h3><button class="mx" data-close="renew-mdl" aria-label="Close">&#10005;</button></div>' +
      '<div class="mbd"><p style="font-size:.84rem;color:var(--tx2);" id="renew-text"></p></div>' +
      '<div class="mft"><button class="btn btn-gh" data-close="renew-mdl">Cancel</button><button class="btn btn-pr" id="renew-submit">Renew</button></div>' +
      "</div></div>");
  }

  async function change(listing, path, done) {
    try {
      var r = await GIKI.api("POST", "/listings/" + listing.id + "/" + path);
      GIKI.toast(done, "ok");
      return r.listing;
    } catch (err) {
      GIKI.fail(err);
      return null;
    }
  }

  function renew(listing) {
    ensureRenewModal();
    var days = GIKI.meta.listing_days || 30;
    var until = new Date(Date.now() + days * 86400000).toLocaleDateString("en-PK", { day: "numeric", month: "short", year: "numeric" });
    $("renew-text").textContent = (listing.state === "expired" ? "Put “" + listing.title + "” back on the marketplace" :
      "Keep “" + listing.title + "” on the marketplace") + " for another " + days + " days, until " + until + ".";
    return new Promise(function (resolve) {
      var btn = $("renew-submit"), modal = $("renew-mdl"), settled = false;
      function finish(v) {
        if (settled) return;
        settled = true;
        btn.onclick = null;
        observer.disconnect();
        resolve(v);
      }
      // Resolve null if the dialog is dismissed.
      var observer = new MutationObserver(function () { if (!modal.classList.contains("open")) finish(null); });
      observer.observe(modal, { attributes: true, attributeFilter: ["class"] });
      btn.onclick = async function () {
        GIKI.setBusy(btn, true, "Renewing…");
        try {
          var r = await GIKI.api("POST", "/listings/" + listing.id + "/renew");
          GIKI.toast(listing.state === "expired" ? "Your listing is live again" : "Renewed for another " + days + " days", "ok");
          finish(r.listing);
          GIKI.closeMdl("renew-mdl");
        } catch (err) {
          GIKI.fail(err);
        } finally {
          GIKI.setBusy(btn, false);
        }
      };
      GIKI.openMdl("renew-mdl");
    });
  }

  /**
   * Run one action. Resolves to the updated listing (true for delete), or to null if it was
   * cancelled or failed (the error is already shown).
   */
  GIKI.listingAction = async function (action, listing) {
    if (action === "reserve") return change(listing, "reserve", "Marked as reserved");
    if (action === "release") return change(listing, "release", "Available again");
    if (action === "renew") return renew(listing);
    if (action === "sold") {
      if (!(await GIKI.confirm("Mark as sold?", "“" + listing.title + "” will show as SOLD. This is final: " +
          "a sold listing can't be put back on sale. If a buyer has only promised to take it, reserve it instead.", "Mark Sold"))) return null;
      return change(listing, "sold", "Marked as sold");
    }
    if (action === "delete") {
      if (!(await GIKI.confirm("Delete this listing?", "“" + listing.title + "” and its photos will be permanently deleted. This can't be undone.", "Delete", true))) return null;
      try {
        await GIKI.api("DELETE", "/listings/" + listing.id);
        GIKI.toast("Listing deleted", "ok");
        return true;
      } catch (err) {
        GIKI.fail(err);
      }
    }
    return null;
  };

  GIKI.actionsFor = function (l) {
    var list = ACTIONS[l.state] || [];
    if (l.state === "active" && l.expires_at && new Date(l.expires_at) - Date.now() < RENEW_FROM_DAYS * 86400000) {
      list = list.concat(["renew"]);
    }
    return list;
  };
  GIKI.actionLabel = function (a) { return LABELS[a]; };

  /** Buttons for a seller's own listing card. */
  GIKI.ownerButtons = function (l) {
    function button(a, style) {
      return '<button class="btn btn-gh btn-sm" data-act="' + a + '" data-id="' + l.id + '"' + (style || "") + ">" + LABELS[a] + "</button>";
    }
    return (l.state !== "removed" ? '<a class="btn btn-gh btn-sm" href="create-listing.html?edit=' + l.id + '">Edit</a>' : "") +
      GIKI.actionsFor(l).map(function (a) { return button(a); }).join("") + button("delete", ' style="color:var(--er);"');
  };
})();
