"""How a story page shows its animation: the figure in the story header
(top right, beside the receipt), its stylesheet, and a small script that
adds a pause button and, while the demo video plays, shows the scene of the
step the video is on."""

from __future__ import annotations

from typeguard import typechecked


@typechecked
def figure_html(*, svg: str, story_id: str) -> str:
    """The animation box for the story header."""
    return (
        '<figure class="story-anim-box">\n'
        f"{svg}\n"
        '<figcaption class="story-anim-bar">'
        '<button type="button" id="story-anim-toggle" class="toggle-btn"'
        ' aria-pressed="false">Pause</button>'
        f'<a href="../assets/animations/{story_id}.svg">open the animation</a>'
        "</figcaption>\n"
        "</figure>\n"
    )


@typechecked
def story_anim_css() -> str:
    return """
/* Story animation, top right of the story header */
.story-anim-box {
  float: right;
  width: min(420px, 38%);
  margin: 0 0 0.6rem 1rem;
}
.story-anim-box svg.story-anim {
  width: 100%;
  height: auto;
  display: block;
  border-radius: 14px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.12);
}
.story-anim-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.78rem;
  margin-top: 0.3rem;
  color: var(--text-muted);
}
.story-anim-bar a { color: var(--text-muted); }
@media (max-width: 1100px) {
  .story-anim-box {
    float: none; width: 100%; max-width: 520px; margin: 0 0 1rem;
  }
}
"""


@typechecked
def story_anim_js() -> str:
    return r"""(function() {
  'use strict';
  var svg = document.querySelector('svg.story-anim');
  if (!svg || !svg.getAnimations) return;
  var scenes = JSON.parse(svg.getAttribute('data-scenes') || '[]');
  var total = parseFloat(svg.getAttribute('data-duration') || '0') * 1000;
  var FADE = 300;
  function anims() { return svg.getAnimations({subtree: true}); }
  function now() {
    var a = anims()[0];
    return a && a.currentTime !== null ? a.currentTime % total : 0;
  }
  function seek(ms) { anims().forEach(function(a) { a.currentTime = ms; }); }

  var btn = document.getElementById('story-anim-toggle');
  var paused = false;
  function setPaused(p) {
    paused = p;
    anims().forEach(function(a) { if (p) a.pause(); else a.play(); });
    if (btn) {
      btn.textContent = p ? 'Play' : 'Pause';
      btn.setAttribute('aria-pressed', p ? 'true' : 'false');
    }
  }
  if (btn) btn.addEventListener('click', function() { setPaused(!paused); });

  // Follow the demo video: show the scene of the step the video is on.
  var video = document.getElementById('demo-video');
  if (!video || typeof TIMESTAMPS === 'undefined' ||
      typeof NODE_LAYERS === 'undefined') return;
  var keys = Object.keys(TIMESTAMPS)
    .filter(function(k) {
      return k.indexOf('__') === -1 && TIMESTAMPS[k] !== null;
    })
    .sort(function(a, b) { return TIMESTAMPS[a] - TIMESTAMPS[b]; });
  function sceneFor(layer) {
    var hit = null;
    scenes.forEach(function(s) {
      var fits = s.layers.indexOf(layer) >= 0;
      if (fits && (!hit || (s.focus && !hit.focus))) hit = s;
    });
    return hit;
  }
  video.addEventListener('timeupdate', function() {
    if (video.paused || !keys.length) return;
    var t = video.currentTime, node = keys[0];
    keys.forEach(function(k) { if (TIMESTAMPS[k] <= t) node = k; });
    var scene = sceneFor(NODE_LAYERS[node]);
    if (!scene) return;
    var cur = now();
    var from = scene.start * 1000 + FADE, to = scene.end * 1000 - FADE - 150;
    if (cur < from || cur > to) seek(from);
  });
})();
"""
