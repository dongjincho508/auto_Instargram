// Builds every animation up front, paused; the renderer drives time with seek(ms).
const SWAP = 250;   // scene transition
const STEP = 80;    // gap between lines
const RISE = 360;   // one line rising into place
let anims = [];

// Big numbers shrink to fit their line (down to 96px) instead of overflowing.
function shrink() {
  document.querySelectorAll(".big").forEach(el => {
    let size = parseFloat(getComputedStyle(el).fontSize);
    while (el.scrollWidth > el.clientWidth + 1 && size > 96) {
      size -= 8;
      el.style.fontSize = size + "px";
    }
  });
}

window.buildTimeline = function () {
  shrink();
  anims.forEach(a => a.cancel());
  anims = [];
  if (document.body.classList.contains("carousel")) return 0;
  const scenes = [...document.querySelectorAll(".scene")];
  scenes.forEach((sc, i) => {
    const start = +sc.dataset.start, end = +sc.dataset.end, d = Math.max(end - start, 1);
    const last = i === scenes.length - 1;
    const a = Math.min(SWAP / d, 0.45), b = Math.max(1 - SWAP / d, 0.55);
    const frames = i === 0
      ? [{opacity: 1, transform: "none"}]
      : [{opacity: 0, transform: "translateX(64px)", offset: 0}, {opacity: 1, transform: "none", offset: a}];
    if (last) frames.push({opacity: 1, transform: "none", offset: 1});
    else frames.push({opacity: 1, transform: "none", offset: b},
                     {opacity: 0, transform: "translateX(-64px)", offset: 1});
    if (frames.length === 1) frames.push({opacity: 1, transform: "none"});
    anims.push(sc.animate(frames, {delay: start, duration: d, fill: "none", easing: "linear"}));

    const lines = [...sc.querySelectorAll(".ln")];
    const bubbles = lines.filter(el => el.hasAttribute("data-bubble"));
    const gap = bubbles.length ? Math.min(700, Math.max(STEP, (d - SWAP - RISE) / bubbles.length)) : 0;
    let k = 0, b_i = 0;
    lines.forEach(el => {
      const lead = i === 0 ? 0 : SWAP * 0.6;
      const at = el.hasAttribute("data-bubble") ? start + lead + (b_i++) * gap : start + lead + (k++) * STEP;
      anims.push(el.animate(
        [{opacity: 0, transform: "translateY(32px)"}, {opacity: 1, transform: "none"}],
        {delay: at, duration: i === 0 && k === 1 ? 1 : RISE, fill: "both", easing: "cubic-bezier(.2,.7,.2,1)"}));
    });
  });
  anims.forEach(a => a.pause());
  return anims.length;
};

// Sets every animation to time ms; returns a signature that changes only when a frame would.
window.seek = function (ms) {
  let sig = "";
  for (const a of anims) {
    a.currentTime = ms;
    const p = a.effect.getComputedTiming().progress;
    sig += p === null ? "n," : p.toFixed(4) + ",";
  }
  return sig;
};

window.showOnly = function (i) {
  document.querySelectorAll(".scene").forEach(sc => sc.classList.toggle("on", +sc.dataset.i === i));
};

window.overflow = function () {
  const out = [];
  document.querySelectorAll("[data-fit]").forEach(el => {
    if (el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1) {
      out.push({scene: +el.closest(".scene").dataset.i, field: el.dataset.fit});
    }
  });
  // The whole scene must fit its content area too (layout offsets ignore animation transforms).
  document.querySelectorAll(".stage").forEach(st => {
    const kids = [...st.children];
    if (!kids.length) return;
    const top = Math.min(...kids.map(k => k.offsetTop));
    const bottom = Math.max(...kids.map(k => k.offsetTop + k.offsetHeight));
    if (top < -1 || bottom > st.clientHeight + 1) {
      out.push({scene: +st.closest(".scene").dataset.i, field: "scene"});
    }
  });
  return out;
};
