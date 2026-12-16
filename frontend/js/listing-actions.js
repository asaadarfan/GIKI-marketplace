/* Seller actions on a listing (mark sold, relist, delete), shared by the
 * listing detail page and the "My Listings" tab. Each returns a Promise that
 * resolves to the updated listing (or true for delete), or null if cancelled
 * or failed (the error is already shown). */
(function () {
  "use strict";
  var $ = GIKI.$;

  function ensureRelistModal() {
    if ($("relist-mdl")) return;
    var opts = GIKI.meta.durations.map(function (d) {
      return '<option value="' + d + '"' + (d === 14 ? " selected" : "") + ">" + d + " days" + (d === 14 ? " (recommended)" : "") + "</option>";
    }).join("");
    document.body.insertAdjacentHTML("beforeend",
      '<div class="mov" id="relist-mdl"><div class="mdl" style="max-width:400px;">' +
      '<div class="mhd"><h3>Relist Item</h3><button class="mx" data-close="relist-mdl" aria-label="Close">&#10005;</button></div>' +
      '<div class="mbd"><p style="font-size:.84rem;color:var(--tx2);margin-bottom:.8rem;" id="relist-text"></p>' +
      '<div class="fg"><label class="lbl" for="relist-dur">Listing Duration</label><select class="fc" id="relist-dur">' + opts + "</select></div></div>" +
      '<div class="mft"><button class="btn btn-gh" data-close="relist-mdl">Cancel</button><button class="btn btn-pr" id="relist-submit">Relist</button></div>' +
      "</div></div>");
  }

  GIKI.markSold = async function (listing) {
    var ok = await GIKI.confirm("Mark as sold?", "“" + listing.title + "” will show as SOLD and buyers can no longer start new chats about it.", "Mark Sold");
    if (!ok) return null;
    try {
      var r = await GIKI.api("POST", "/listings/" + listing.id + "/sold");
      GIKI.toast("Marked as sold", "ok");
      return r.listing;
    } catch (err) {
      GIKI.fail(err);
      return null;
    }
  };

  GIKI.relist = function (listing) {
    ensureRelistModal();
    $("relist-text").textContent = "Put “" + listing.title + "” back on the marketplace.";
    return new Promise(function (resolve) {
      var btn = $("relist-submit"), modal = $("relist-mdl"), settled = false;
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
        GIKI.setBusy(btn, true, "Relisting…");
        try {
          var r = await GIKI.api("POST", "/listings/" + listing.id + "/relist", { duration: Number($("relist-dur").value) });
          GIKI.toast("Your listing is live again", "ok");
          var updated = r.listing;
          finish(updated);
          GIKI.closeMdl("relist-mdl");
        } catch (err) {
          GIKI.fail(err);
        } finally {
          GIKI.setBusy(btn, false);
        }
      };
      GIKI.openMdl("relist-mdl");
    });
  };

  GIKI.deleteListing = async function (listing) {
    var ok = await GIKI.confirm("Delete this listing?", "“" + listing.title + "” and its photos will be permanently deleted. This can't be undone.", "Delete", true);
    if (!ok) return null;
    try {
      await GIKI.api("DELETE", "/listings/" + listing.id);
      GIKI.toast("Listing deleted", "ok");
      return true;
    } catch (err) {
      GIKI.fail(err);
      return null;
    }
  };

  /** Buttons for a seller's own listing card, keyed by state. */
  GIKI.ownerButtons = function (l) {
    var b = [];
    if (l.state !== "removed") b.push('<a class="btn btn-gh btn-sm" href="create-listing.html?edit=' + l.id + '">Edit</a>');
    if (l.state === "active" || l.state === "expired") b.push('<button class="btn btn-gh btn-sm" data-act="sold" data-id="' + l.id + '">Mark Sold</button>');
    if (l.state === "sold" || l.state === "expired") b.push('<button class="btn btn-gh btn-sm" data-act="relist" data-id="' + l.id + '">Relist</button>');
    b.push('<button class="btn btn-gh btn-sm" data-act="delete" data-id="' + l.id + '" style="color:var(--er);">Delete</button>');
    return b.join("");
  };

})();
