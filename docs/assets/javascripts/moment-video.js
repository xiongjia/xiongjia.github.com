// moment-video.js — progressively enhance moment videos with Plyr.
//
// Moment markdown embeds videos as raw <video class="moment-video"> markup
// (see scripts/create_moment.py). Without JS the native controls still play;
// this script upgrades them to Plyr's custom controls when Plyr is loaded
// (loaded site-wide via extra_javascript in mkdocs.yml). The icon sprite is
// self-hosted next to plyr.min.js — resolved from this script's own URL so it
// works under a base_url / hashed asset names too.
(function () {
  "use strict";

  const scriptEl = document.currentScript;
  const iconUrl = scriptEl
    ? new URL("../images/plyr.svg", scriptEl.src).href
    : "/assets/images/plyr.svg";

  function enhance() {
    if (typeof Plyr === "undefined") return;
    document.querySelectorAll("video.moment-video").forEach(function (el) {
      if (el.dataset.plyrReady === "1") return;
      el.dataset.plyrReady = "1";
      try {
        new Plyr(el, {
          iconUrl: iconUrl,
          controls: [
            "play-large",
            "play",
            "progress",
            "current-time",
            "duration",
            "mute",
            "volume",
            "fullscreen",
          ],
          tooltips: { controls: true, seek: true },
        });
      } catch (err) {
        el.dataset.plyrReady = "0"; // keep native controls as the fallback
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", enhance, { once: true });
  } else {
    enhance();
  }
  // Material instant navigation swaps page content without reloading scripts
  if (typeof document$ !== "undefined" && document$ && document$.subscribe) {
    document$.subscribe(enhance);
  }
})();
