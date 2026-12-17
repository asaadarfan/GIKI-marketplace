/* Help & Safety and Rules & Privacy: readable without signing in. */
(function () {
  "use strict";
  var esc = GIKI.esc;

  GIKI.boot({ guests: true }).then(function () {
    document.querySelectorAll("[data-prohibited]").forEach(function (el) {
      el.innerHTML = GIKI.meta.prohibited_items.map(function (x) { return "<span>" + esc(x) + "</span>"; }).join("");
    });
    if (GIKI.$("points")) {
      GIKI.$("points").innerHTML = GIKI.meta.meeting_points.map(function (x) {
        return '<span class="bdg bp">&#128205; ' + esc(x) + "</span>";
      }).join("");
    }
    // The lists above push content down, so jump to #privacy and the like again.
    var target = window.location.hash && document.getElementById(window.location.hash.slice(1));
    if (target) target.scrollIntoView();
  }).catch(GIKI.fail);
})();
