/* Gakuran TikTok-style video player.
 * - single tap: play / pause
 * - double tap: like with animated heart burst
 * - buffering shows black skeleton + spinner
 * - seek bar + time
 * - mute toggle
 * - on mobile FYP, autoplay when scrolled into view
 */
(function () {
  "use strict";

  function fmt(t) {
    if (!isFinite(t) || t < 0) t = 0;
    var m = Math.floor(t / 60);
    var s = Math.floor(t % 60);
    return m + ":" + (s < 10 ? "0" + s : s);
  }

  function heartSVG() {
    return '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78L12 21.23l8.84-8.84a5.5 5.5 0 0 0 0-7.78z"/></svg>';
  }

  function setupPlayer(root) {
    if (root.__ttPlayer) return;
    root.__ttPlayer = true;

    var video = root.querySelector("[data-video]");
    var poster = root.querySelector("[data-poster]");
    var loading = root.querySelector("[data-loading]");
    var playIcon = root.querySelector("[data-play-icon]");
    var muteBtn = root.querySelector("[data-mute]");
    var muteIcon = root.querySelector("[data-mute-icon]");
    var progressBar = root.querySelector("[data-progress-bar]");
    var timeCur = root.querySelector("[data-time-current]");
    var timeTotal = root.querySelector("[data-time-total]");
    var tap = root.querySelector("[data-tap]");
    var hearts = root.querySelector("[data-hearts]");
    var progress = root.querySelector("[data-progress]");

    var ready = false;
    var lastTap = 0;
    var tapTimer = null;

    function setClass(c, on) { root.classList.toggle(c, on); }

    function markReady() {
      if (ready) return;
      ready = true;
      setClass("is-ready", true);
    }

    if (video) {
      // loading state: show spinner until we have enough data
      video.addEventListener("waiting", function () { setClass("is-buffering", true); });
      video.addEventListener("playing", function () {
        setClass("is-buffering", false);
        setClass("is-playing", true);
        setClass("is-paused", false);
        markReady();
        if (poster) poster.style.opacity = "0";
      });
      video.addEventListener("pause", function () {
        setClass("is-playing", false);
        setClass("is-paused", true);
      });
      video.addEventListener("canplay", markReady);
      video.addEventListener("loadedmetadata", function () {
        markReady();
        if (timeTotal) timeTotal.textContent = fmt(video.duration);
        // respect preload: don't auto-hide poster until first play
      });
      video.addEventListener("timeupdate", function () {
        if (!video.duration) return;
        var pct = (video.currentTime / video.duration) * 100;
        if (progressBar) progressBar.style.width = pct + "%";
        if (timeCur) timeCur.textContent = fmt(video.currentTime);
      });
      video.addEventListener("ended", function () {
        // loop is set, but be safe
        video.currentTime = 0;
        video.play().catch(function () {});
      });

      // if poster has loaded its image, hide spinner early
      if (poster) {
        if (poster.complete) markReady();
        else poster.addEventListener("load", markReady);
      } else {
        // no poster: keep spinner until canplay
      }
    } else {
      // no actual video (placeholder): hide spinner after a beat
      setTimeout(markReady, 400);
    }

    // play / pause toggle
    function togglePlay() {
      if (!video) return;
      if (video.paused) {
        video.play().catch(function () {});
      } else {
        video.pause();
      }
    }

    // like burst
    function burstHeart(x, y) {
      var el = document.createElement("span");
      el.className = "tt-heart";
      el.style.left = x + "px";
      el.style.top = y + "px";
      el.innerHTML = heartSVG();
      hearts.appendChild(el);
      setTimeout(function () { el.remove(); }, 850);

      // also toggle the like action button in the card (if any)
      var card = root.closest(".video-card") || document;
      var likeBtn = card.querySelector(".action-btn.like");
      if (likeBtn && !likeBtn.classList.contains("is-liked")) {
        likeBtn.classList.add("is-liked");
        var count = likeBtn.querySelector("[data-count]");
        if (count) {
          var n = parseInt(count.textContent.replace(/[^0-9]/g, ""), 10) || 0;
          count.textContent = (n + 1).toLocaleString();
        }
        var vid = root.getAttribute("data-video-id");
        if (vid && window.fetch) fetch("/api/like/" + vid, { method: "POST" });
      }
    }

    // tap / double-tap detection
    if (tap) {
      tap.addEventListener("click", function (e) {
        var now = Date.now();
        var rect = root.getBoundingClientRect();
        var x = e.clientX - rect.left;
        var y = e.clientY - rect.top;
        if (now - lastTap < 280) {
          clearTimeout(tapTimer);
          tapTimer = null;
          burstHeart(x, y);
        } else {
          tapTimer = setTimeout(function () { togglePlay(); }, 280);
        }
        lastTap = now;
      });
    }

    // mute
    if (muteBtn) {
      muteBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        if (!video) return;
        video.muted = !video.muted;
        muteBtn.setAttribute("aria-label", video.muted ? "Unmute" : "Mute");
        // icon swap is handled via CSS / inner in app.js if desired
        muteBtn.dataset.muted = video.muted ? "1" : "0";
      });
    }

    // seek bar click
    if (progress && video) {
      progress.addEventListener("click", function (e) {
        if (!video.duration) return;
        var bar = progress.querySelector(".tt-player__progress-bar");
        var r = bar.getBoundingClientRect();
        var ratio = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width));
        video.currentTime = ratio * video.duration;
      });
    }

    // expose for external control
    root.__tt = {
      play: function () { if (video) video.play().catch(function () {}); },
      pause: function () { if (video) video.pause(); }
    };
  }

  function initAll() {
    document.querySelectorAll("[data-player]").forEach(setupPlayer);
  }

  // IntersectionObserver: autoplay the most-visible player on mobile FYP,
  // pause others.
  function setupAutopause() {
    if (!("IntersectionObserver" in window)) return;
    var players = Array.prototype.slice.call(document.querySelectorAll("[data-player]"));
    if (!players.length) return;

    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        var root = en.target;
        if (!root.__tt) return;
        if (en.intersectionRatio >= 0.7) {
          root.__tt.play();
        } else {
          root.__tt.pause();
        }
      });
    }, { threshold: [0, 0.5, 0.7, 0.9] });

    players.forEach(function (p) { io.observe(p); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initAll();
    setupAutopause();
  });

  // re-scan when pjax-style content is injected
  window.GakuranPlayer = { setupAll: initAll };
})();
