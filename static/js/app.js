/* Gakuran interactions: follow/like/save/comment wiring + mobile tweaks. */
(function () {
  "use strict";

  function postJSON(url, data) {
    return fetch(url, {
      method: "POST",
      headers: { "Accept": "application/json" },
      body: data || undefined
    }).then(function (r) { return r.json(); }).catch(function () { return {}; });
  }

  function parseCount(s) {
    if (!s) return 0;
    var t = s.trim().toUpperCase();
    var m = t.match(/^([\d.]+)\s*([KMB])?/);
    if (!m) return parseInt(t.replace(/[^0-9]/g, ""), 10) || 0;
    var n = parseFloat(m[1]);
    if (m[2] === "K") n *= 1e3;
    else if (m[2] === "M") n *= 1e6;
    else if (m[2] === "B") n *= 1e9;
    return Math.round(n);
  }

  function fmt(n) {
    n = parseInt(n, 10) || 0;
    if (n < 1000) return String(n);
    if (n < 1e6) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "K";
    if (n < 1e9) return (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M";
    return (n / 1e9).toFixed(1).replace(/\.0$/, "") + "B";
  }

  function bumpCount(btn, delta) {
    var el = btn.querySelector("[data-count]") || btn.querySelector(".count");
    if (!el) return;
    el.textContent = fmt(Math.max(0, parseCount(el.textContent) + delta));
  }

  document.addEventListener("click", function (e) {
    // Follow button
    var follow = e.target.closest(".follow-btn");
    if (follow) {
      e.preventDefault();
      var uid = follow.dataset.uid;
      if (!uid) {
        follow.classList.toggle("following");
        follow.textContent = follow.classList.contains("following") ? "Following" : "Follow";
        return;
      }
      postJSON("/api/follow/" + uid).then(function (data) {
        if (data && data.ok) {
          follow.classList.toggle("following", !!data.following);
          follow.textContent = data.following ? "Following" : "Follow";
        }
      });
      return;
    }

    // Like / Save action buttons (rail under each player)
    var likeBtn = e.target.closest(".action-btn.like");
    if (likeBtn && !e.target.closest(".tt-player")) {
      likeBtn.classList.toggle("is-liked");
      bumpCount(likeBtn, likeBtn.classList.contains("is-liked") ? 1 : -1);
      var card = likeBtn.closest("[data-video-id]");
      var vid = card && card.getAttribute("data-video-id");
      if (vid) postJSON("/api/like/" + vid);
      return;
    }

    var saveBtn = e.target.closest(".action-btn.save");
    if (saveBtn) {
      saveBtn.classList.toggle("is-saved");
      bumpCount(saveBtn, saveBtn.classList.contains("is-saved") ? 1 : -1);
      var scard = saveBtn.closest("[data-video-id]");
      var svid = scard && scard.getAttribute("data-video-id");
      if (svid) postJSON("/api/save/" + svid);
      return;
    }
  });

  // Comment forms
  document.addEventListener("submit", function (e) {
    var form = e.target.closest(".comment-form");
    if (!form) return;
    e.preventDefault();
    var input = form.querySelector('input[name="text"]');
    var vid = form.dataset.videoId;
    if (!input.value.trim() || !vid) return;
    var fd = new FormData();
    fd.append("text", input.value.trim());
    fetch("/api/comment/" + vid, { method: "POST", body: fd })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data && data.ok) {
          var list = document.querySelector('[data-e2e="comment-list"]');
          var div = document.createElement("div");
          div.className = "comment";
          div.innerHTML =
            '<img class="avatar" width="38" height="38" src="' + data.comment.user.avatarLarger + '">' +
            '<div><div class="c-meta"><span class="c-author"></span> ' +
            '<span class="c-time">just now</span></div>' +
            '<div class="c-text"></div></div>';
          div.querySelector(".c-author").textContent = data.comment.user.nickname;
          div.querySelector(".c-text").textContent = data.comment.text;
          var header = list.querySelector('div[style*="padding"]');
          list.insertBefore(div, header ? header.nextSibling : list.firstChild);
          input.value = "";
        } else if (data && data.error === "login required") {
          window.location = "/login";
        }
      });
  });

  // Prevent body scroll bounce on iOS when interacting with feed players
  document.addEventListener("touchmove", function (e) {
    if (e.target.closest(".tt-player__progress")) e.preventDefault();
  }, { passive: false });
})();
