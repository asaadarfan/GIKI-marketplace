/* Create / edit a listing: 3-step wizard with live preview, client-side image
 * compression, draft auto-save (create mode) and server-side validation. */
(function () {
  "use strict";
  var $ = GIKI.$, esc = GIKI.esc;
  var MAX_PHOTOS = 5, MAX_SPOTS = 3;
  var editId = parseInt(GIKI.qs("edit"), 10) || null;
  var curSt = 1;
  var photos = [];   // {id, url} for existing photos, {dataUrl} for new ones
  var selSpots = [];
  var draftKey = null;
  var ready = false;
  var acknowledged = false;  // has seen the list of prohibited items

  var FIELD_MAP = {
    category: ["icat", "ecat", 1], title: ["ititl", "etitl", 1], description: ["idesc", "edesc", 1],
    condition: ["icond", "econd", 1], images: [null, "ephoto", 2], price: ["ipric", "epric", 2],
    spots: [null, "espot", 3],
  };

  function showE(field, msg) {
    var m = FIELD_MAP[field];
    if (m[0]) $(m[0]).classList.add("err");
    $(m[1]).textContent = msg;
    $(m[1]).classList.add("show");
  }
  function clrE(field) {
    var m = FIELD_MAP[field];
    if (m[0]) $(m[0]).classList.remove("err");
    $(m[1]).classList.remove("show");
  }

  // ---------------------------------------------------------------- steps

  function goSt(n) {
    if (n > curSt) {
      for (var s = curSt; s < n; s++) if (!valSt(s)) { if (s !== curSt) goSt(s); return; }
    }
    curSt = n;
    [1, 2, 3].forEach(function (i) {
      $("pan" + i).style.display = i === n ? "block" : "none";
      var st = $("st" + i);
      st.className = "step" + (i === n ? " act" : i < n ? " done" : "");
      st.querySelector(".stn").textContent = i < n ? "✓" : i;
    });
    if (n === 3) buildSum();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function valSt(s) {
    var ok = true;
    if (s === 1) {
      if (!$("icat").value) { showE("category", "Please select a category."); ok = false; } else clrE("category");
      var t = $("ititl").value.trim();
      if (t.length < 3) { showE("title", "Please enter a title (min 3 characters)."); ok = false; } else clrE("title");
      var minDesc = (GIKI.meta.limits.description || [10])[0];
      if ($("idesc").value.trim().length < minDesc) { showE("description", "Please describe the item (at least " + minDesc + " characters)."); ok = false; }
      else clrE("description");
      if (!$("icond").value) { showE("condition", "Please select a condition."); ok = false; } else clrE("condition");
    }
    if (s === 2) {
      if (!photos.length) { showE("images", "Please add at least one photo before continuing."); ok = false; } else clrE("images");
      var pr = Number($("ipric").value);
      if (!pr || pr < 1 || Math.floor(pr) !== pr) { showE("price", "Please enter a valid price (whole rupees)."); ok = false; }
      else if (pr > GIKI.meta.limits.price[1]) { showE("price", "Price must be at most Rs. " + GIKI.meta.limits.price[1].toLocaleString() + "."); ok = false; }
      else clrE("price");
    }
    if (s === 3) {
      if (!selSpots.length) { showE("spots", "Please select at least one meetup spot."); ok = false; } else clrE("spots");
    }
    return ok;
  }

  // ---------------------------------------------------------------- preview & summary

  function upPrev() {
    var t = $("ititl").value, pr = $("ipric").value, co = $("icond").value, ca = $("icat").value;
    $("tcc").textContent = t.length;
    var pt = $("ptitl");
    pt.textContent = t || "Your title here…";
    pt.style.fontStyle = t ? "normal" : "italic";
    pt.style.color = t ? "var(--tx)" : "var(--tx3)";
    var pp = $("ppric");
    pp.textContent = pr ? GIKI.price(pr) : "Rs. —";
    pp.style.color = pr ? "var(--pr)" : "var(--tx3)";
    $("pbdg").innerHTML = co ? GIKI.condBadge(co) : "";
    var cover = photos[0] ? (photos[0].dataUrl || photos[0].url) : null;
    var icon = GIKI.meta.category_icons[ca] || "📦";
    var key = (cover || "") + "|" + icon + "|" + !!ca;
    if (key === lastPreviewKey) return;  // avoid re-inserting a large data URL on every keystroke
    lastPreviewKey = key;
    $("pimg").innerHTML = (cover ? '<img src="' + esc(cover) + '" alt="" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;">' : "") +
      '<span class="fb" style="opacity:' + (ca ? "1" : ".28") + ';' + (cover ? "display:none;" : "") + '">' + esc(icon) + "</span>";
  }
  var lastPreviewKey = null;

  function buildSum() {
    var dur = editId ? "" : "<br><b>Listed for:</b> " + (GIKI.meta.listing_days || 30) + " days";
    $("sumcon").innerHTML = "<b>Title:</b> " + esc($("ititl").value.trim() || "—") +
      "<br><b>Category:</b> " + esc($("icat").value || "—") +
      "<br><b>Condition:</b> " + esc($("icond").value || "—") +
      "<br><b>Price:</b> " + ($("ipric").value ? esc(GIKI.price($("ipric").value)) : "Rs. —") + ($("ineg").checked ? " (negotiable)" : "") +
      "<br><b>Photos:</b> " + photos.length +
      "<br><b>Spots:</b> " + esc(selSpots.join(", ") || "—") + dur;
  }

  // A phone number, or something like "room 214" or "Hostel 5 R-12".
  var PRIVATE_INFO = /(\+?92|\b0)[\s-]*3(?:[\s-]*\d){9}|\b(?:room|rm|r)\b[\s.#:-]*(?:no\.?|number)?[\s.#:-]*[a-z]?-?\d{1,4}\b/i;

  function checkPrivateInfo() {
    $("desc-warn").classList.toggle("hit", PRIVATE_INFO.test($("idesc").value));
    $("spot-warn").classList.toggle("hit", PRIVATE_INFO.test([$("custspot").value].concat(selSpots).join(" | ")));
  }

  // ---------------------------------------------------------------- photos

  function renderThumbs() {
    var h = "";
    for (var i = 0; i < MAX_PHOTOS; i++) {
      var p = photos[i];
      if (p) {
        h += '<div class="thmb ok"><img src="' + esc(p.dataUrl || p.url) + '" alt="Photo ' + (i + 1) + '">' +
          (i === 0 ? '<span class="cover-tag">Cover</span>' : "") +
          '<button type="button" class="rm" data-rm="' + i + '" aria-label="Remove photo ' + (i + 1) + '">&#10005;</button></div>';
      } else {
        h += '<div class="thmb">&#128247;</div>';
      }
    }
    $("thumbs").innerHTML = h;
    upPrev();
  }

  function compress(file) {
    return new Promise(function (resolve, reject) {
      // JPEG and PNG only (FR-10), checked here because the photo is re-encoded before upload.
      if (!/^image\/(jpeg|png)$/.test(file.type)) { reject(new Error("“" + file.name + "” isn't a JPEG or PNG photo.")); return; }
      var reader = new FileReader();
      reader.onerror = function () { reject(new Error("Couldn't read “" + file.name + "”.")); };
      reader.onload = function (e) {
        var img = new Image();
        img.onerror = function () { reject(new Error("Couldn't open “" + file.name + "”. Try a JPEG or PNG.")); };
        img.onload = function () {
          var MAX_W = 1200, MAX_H = 1200, w = img.width, h = img.height;
          if (w > MAX_W) { h = Math.round(h * MAX_W / w); w = MAX_W; }
          if (h > MAX_H) { w = Math.round(w * MAX_H / h); h = MAX_H; }
          var canvas = document.createElement("canvas");
          canvas.width = w;
          canvas.height = h;
          var ctx = canvas.getContext("2d");
          ctx.fillStyle = "#fff";   // transparent PNGs get a white background
          ctx.fillRect(0, 0, w, h);
          ctx.drawImage(img, 0, 0, w, h);
          resolve(canvas.toDataURL("image/jpeg", 0.85));
        };
        img.src = e.target.result;
      };
      reader.readAsDataURL(file);
    });
  }

  async function handleFiles(fileList) {
    var files = Array.prototype.slice.call(fileList);
    var remaining = MAX_PHOTOS - photos.length;
    if (remaining <= 0) { GIKI.toast("Maximum 5 photos allowed", "wn"); return; }
    if (files.length > remaining) GIKI.toast("Max 5 photos — only the first " + remaining + " added", "wn");
    for (var i = 0; i < Math.min(files.length, remaining); i++) {
      try {
        photos.push({ dataUrl: await compress(files[i]) });
        renderThumbs();
        clrE("images");
      } catch (err) {
        GIKI.toast(err.message, "er", 4000);
      }
    }
    if (photos.length) GIKI.toast("Photo " + photos.length + "/5 added", "ok");
  }

  // ---------------------------------------------------------------- spots

  function renderSS() {
    var spots = GIKI.meta.spots.slice();
    selSpots.forEach(function (s) { if (spots.indexOf(s) === -1) spots.push(s); });
    $("ssel").innerHTML = spots.map(function (s) { return GIKI.spotOption(s, selSpots.indexOf(s) !== -1); }).join("");
    checkPrivateInfo();
    if (curSt === 3) buildSum();
  }

  function togSpot(s) {
    var i = selSpots.indexOf(s);
    if (i !== -1) selSpots.splice(i, 1);
    else if (selSpots.length < MAX_SPOTS) selSpots.push(s);
    else { GIKI.toast("Maximum 3 spots allowed", "wn"); return; }
    if (selSpots.length) clrE("spots");
    renderSS();
    trigSave();
  }

  function addCustSpot() {
    var inp = $("custspot"), v = inp.value.trim().replace(/\s+/g, " ");
    if (!v) { GIKI.toast("Please type a spot name", "wn"); return; }
    if (v.length < 2) { GIKI.toast("Spot name is too short", "wn"); return; }
    var lower = selSpots.map(function (s) { return s.toLowerCase(); });
    if (lower.indexOf(v.toLowerCase()) !== -1) { GIKI.toast("Already added", "wn"); return; }
    if (selSpots.length >= MAX_SPOTS) { GIKI.toast("Max 3 spots allowed", "wn"); return; }
    // Reuse the canonical spelling if it matches a standard spot.
    var std = GIKI.meta.spots.filter(function (s) { return s.toLowerCase() === v.toLowerCase(); })[0];
    selSpots.push(std || v);
    inp.value = "";
    clrE("spots");
    renderSS();
    trigSave();
  }

  // ---------------------------------------------------------------- draft (create mode)

  var saveT;
  function trigSave() {
    if (!draftKey || !ready) return;
    clearTimeout(saveT);
    saveT = setTimeout(function () {
      var d = {
        category: $("icat").value, title: $("ititl").value, description: $("idesc").value,
        condition: $("icond").value, price: $("ipric").value, negotiable: $("ineg").checked, spots: selSpots,
      };
      var empty = !d.category && !d.title && !d.description && !d.condition && !d.price && !d.spots.length;
      try {
        if (empty) localStorage.removeItem(draftKey);
        else localStorage.setItem(draftKey, JSON.stringify(d));
      } catch (e) { return; }
      if (!empty) {
        $("drafttext").innerHTML = "&#10003; Draft auto-saved (photos aren't included in drafts)";
        $("draftbar").style.display = "block";
        $("draftdiscard").hidden = false;
      }
    }, 600);
  }

  function restoreDraft() {
    var d;
    try { d = JSON.parse(localStorage.getItem(draftKey) || "null"); } catch (e) { d = null; }
    if (!d) return;
    if (GIKI.meta.categories.indexOf(d.category) !== -1) $("icat").value = d.category;
    $("ititl").value = (d.title || "").slice(0, 80);
    $("idesc").value = (d.description || "").slice(0, 2000);
    if (GIKI.meta.conditions.indexOf(d.condition) !== -1) $("icond").value = d.condition;
    $("ipric").value = d.price || "";
    selSpots = Array.isArray(d.spots) ? d.spots.filter(function (s) { return typeof s === "string"; }).slice(0, MAX_SPOTS) : [];
    $("ineg").checked = d.negotiable === true;
    $("drafttext").innerHTML = "&#8635; Restored your unsaved draft";
    $("draftbar").style.display = "block";
    $("draftdiscard").hidden = false;
  }

  function clearDraft() {
    if (draftKey) { try { localStorage.removeItem(draftKey); } catch (e) { /* ignore */ } }
  }

  // ---------------------------------------------------------------- publish

  async function publish() {
    if (!valSt(1)) { goSt(1); return; }
    if (!valSt(2)) { goSt(2); return; }
    if (!valSt(3)) return;
    if (!editId && !acknowledged) { GIKI.openMdl("ban-mdl"); return; }
    var fd = new FormData();
    fd.append("category", $("icat").value);
    fd.append("title", $("ititl").value.trim());
    fd.append("description", $("idesc").value.trim());
    fd.append("condition", $("icond").value);
    fd.append("price", String(Number($("ipric").value)));
    fd.append("negotiable", $("ineg").checked ? "true" : "false");
    fd.append("spots", JSON.stringify(selSpots));
    if (editId) {
      fd.append("keep_images", JSON.stringify(photos.filter(function (p) { return p.id; }).map(function (p) { return p.id; })));
    } else {
      fd.append("prohibited_ack", "true");
    }
    var n = 0;
    photos.forEach(function (p) {
      if (p.dataUrl) fd.append("images", GIKI.dataUrlToBlob(p.dataUrl), "photo" + (++n) + ".jpg");
    });
    // Note: in edit mode, kept photos come first, then new ones (server order).
    var btn = $("pbtn");
    GIKI.setBusy(btn, true, editId ? "Saving…" : "Publishing…");
    try {
      var r = editId ? await GIKI.api("PUT", "/listings/" + editId, fd) : await GIKI.api("POST", "/listings", fd);
      clearDraft();
      draftKey = null;
      $("draftbar").style.display = "none";
      $("ok-view").href = "listing-detail.html?id=" + r.listing.id;
      if (editId) {
        $("ok-title").textContent = "Changes Saved!";
        $("ok-text").textContent = "Your listing has been updated.";
      }
      GIKI.openMdl("ok-mdl");
    } catch (err) {
      if (err.redirecting) return;
      var first = 4;
      Object.keys(err.fields || {}).forEach(function (f) {
        if (FIELD_MAP[f]) { showE(f, err.fields[f]); first = Math.min(first, FIELD_MAP[f][2]); }
      });
      if (first < 4 && first !== curSt) goSt(first);
      GIKI.fail(err);
    } finally {
      GIKI.setBusy(btn, false);
    }
  }

  // ---------------------------------------------------------------- setup

  function fillSelects() {
    var m = GIKI.meta;
    $("icat").innerHTML = '<option value="">Select category…</option>' + m.categories.map(function (c) {
      return '<option value="' + esc(c) + '">' + esc(c) + "</option>";
    }).join("");
    $("icond").innerHTML = '<option value="">Select condition…</option>' + m.conditions.map(function (c) {
      return '<option value="' + esc(c) + '">' + esc(c) + " — " + esc(m.condition_hints[c] || "") + "</option>";
    }).join("");
    $("durdays").textContent = m.listing_days || 30;
  }

  async function loadForEdit() {
    var r;
    try {
      r = await GIKI.api("GET", "/listings/" + editId);
    } catch (err) {
      if (!err.redirecting) { GIKI.fail(err); setTimeout(function () { window.location.href = "profile.html#listings"; }, 1500); }
      return false;
    }
    var l = r.listing;
    if (!l.is_owner) { GIKI.toast("You can only edit your own listings", "er"); setTimeout(function () { window.location.href = "listing-detail.html?id=" + l.id; }, 1200); return false; }
    if (l.state === "removed") { GIKI.toast("This listing was removed by a moderator and can't be edited", "er"); setTimeout(function () { window.location.href = "listing-detail.html?id=" + l.id; }, 1500); return false; }
    document.title = "Edit Listing — GIKI Marketplace";
    $("pghead").textContent = "Edit Listing";
    $("pgsub").innerHTML = 'Update “' + esc(l.title) + '”. <a href="listing-detail.html?id=' + l.id + '" style="color:var(--pr);font-weight:600;">Cancel</a>';
    $("pbtn").innerHTML = "&#128190; Save Changes";
    $("durwrap").hidden = true;
    if (GIKI.meta.categories.indexOf(l.category) === -1) {
      // The category was deactivated since; this listing may keep it.
      $("icat").insertAdjacentHTML("beforeend", '<option value="' + esc(l.category) + '">' + esc(l.category) + "</option>");
    }
    $("icat").value = l.category;
    $("ititl").value = l.title;
    $("idesc").value = l.description;
    $("icond").value = l.condition;
    $("ipric").value = l.price;
    $("ineg").checked = !!l.negotiable;
    selSpots = l.spots.slice();
    photos = l.images.map(function (im) { return { id: im.id, url: im.url }; });
    return true;
  }

  GIKI.boot({ active: "create-listing.html" }).then(async function (user) {
    fillSelects();
    acknowledged = user.prohibited_ack;
    $("ban-list").innerHTML = GIKI.meta.prohibited_items.map(function (x) { return "<span>" + esc(x) + "</span>"; }).join("");
    $("ban-ok").addEventListener("click", function () {
      acknowledged = true;
      GIKI.closeMdl("ban-mdl");
      publish();
    });
    if (editId) {
      if (!(await loadForEdit())) return;
    } else {
      draftKey = "giki_draft_" + user.id;
      restoreDraft();
    }
    renderSS();
    renderThumbs();
    ready = true;

    ["icat", "ititl", "idesc", "icond", "ipric", "ineg"].forEach(function (fid) {
      $(fid).addEventListener("input", function () { upPrev(); trigSave(); });
      $(fid).addEventListener("change", function () { upPrev(); trigSave(); });
    });
    $("idesc").addEventListener("input", checkPrivateInfo);
    $("custspot").addEventListener("input", checkPrivateInfo);
    document.querySelectorAll("[data-step]").forEach(function (b) {
      b.addEventListener("click", function () { goSt(Number(b.getAttribute("data-step"))); });
    });
    $("upz").addEventListener("click", function () { $("fileInput").click(); });
    $("upz").addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("fileInput").click(); } });
    $("fileInput").addEventListener("change", function () {
      var files = this.files;
      handleFiles(files).then(function () { $("fileInput").value = ""; });
    });
    $("thumbs").addEventListener("click", function (e) {
      var rm = e.target.closest("[data-rm]");
      if (!rm) return;
      photos.splice(Number(rm.getAttribute("data-rm")), 1);
      renderThumbs();
    });
    $("ssel").addEventListener("click", function (e) {
      var o = e.target.closest("[data-spot]");
      if (o) togSpot(o.getAttribute("data-spot"));
    });
    $("ssel").addEventListener("keydown", function (e) {
      var o = e.target.closest("[data-spot]");
      if (o && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); togSpot(o.getAttribute("data-spot")); }
    });
    $("addspot").addEventListener("click", addCustSpot);
    $("custspot").addEventListener("keydown", function (e) { if (e.key === "Enter") { e.preventDefault(); addCustSpot(); } });
    $("draftdiscard").addEventListener("click", function () {
      clearDraft();
      window.location.reload();
    });
    $("pbtn").addEventListener("click", publish);
  }).catch(GIKI.fail);
})();
