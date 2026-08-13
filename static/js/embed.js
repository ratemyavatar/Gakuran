/* Placeholder loader — mirrors tiktok.com/embed.js which upgrades blockquotes
   into iframe players. In this replica the blockquote already links to the
   watch page. */
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('blockquote.tiktok-embed').forEach(function (bq) {
    bq.style.border = '1px solid rgba(255,255,255,.12)';
    bq.style.borderRadius = '8px';
    bq.style.padding = '12px';
    bq.style.background = '#111';
    bq.style.color = '#fff';
  });
});
