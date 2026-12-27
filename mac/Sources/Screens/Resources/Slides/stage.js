// Shows a deck: one slide as large as it fits, and a row of small ones to go
// to another. The arrow keys turn the slides. When it presents, only the
// slide is left, and a press goes on to the next one. It acts only on presses
// and keys that are real, never on ones a page made up.
const WIDTH = 1920, HEIGHT = 1080;
const presents = () => document.documentElement.hasAttribute("data-presents");
let frame, stage, row, deck, slides = [], smalls = [], shown = 0;
// What else is to happen once a slide is shown.
const turned = [];

const fit = () => {
  const room = stage.getBoundingClientRect();
  const scale = Math.min(room.width / WIDTH, room.height / HEIGHT);
  frame.style.transform = `translate(-50%, -50%) scale(${scale})`;
};

const go = (to) => {
  shown = Math.min(Math.max(to, 0), slides.length - 1);
  slides.forEach(({ slide, display }, place) => {
    // Written on the slide itself, where no style of the deck wins over it.
    if (place === shown) slide.style.display = display;
    else slide.style.setProperty("display", "none", "important");
  });
  smalls.forEach((small, place) => small.setAttribute("aria-current", String(place === shown)));
  smalls[shown]?.scrollIntoView({ block: "nearest", inline: "nearest" });
  say(JSON.stringify({ slide: shown + 1, of: slides.length }));
  for (const run of turned) run();
};

// A small slide is a copy in a shadow of its own, so the deck's style draws it
// as it draws the large one. The copy has no part ids: a part is there once.
const smallOf = (slide, place, styles) => {
  const button = document.createElement("button");
  button.setAttribute("aria-label", `${place + 1}. ${slide.querySelector("h1, h2, h3")?.textContent.trim() ?? ""}`);
  const holder = document.createElement("div");
  const copy = slide.cloneNode(true);
  for (const each of [copy, ...copy.querySelectorAll("*")]) {
    each.removeAttribute("data-part");
    // What a comment marks is marked on the large slide.
    each.removeAttribute("data-lamplighter");
  }
  const inside = holder.attachShadow({ mode: "open" });
  inside.adoptedStyleSheets = styles;
  inside.append(copy);
  button.append(holder);
  button.addEventListener("click", (event) => event.isTrusted && go(place));
  return button;
};

const sheet = (css) => {
  const made = new CSSStyleSheet();
  made.replaceSync(css);
  return made;
};

// Takes in the slides that are in the page now.
const read = () => {
  slides = [...deck.querySelectorAll("section")].map((slide) => ({ slide, display: slide.style.display }));
  lamplighter.charts.draw();
  const styles = [...deck.querySelectorAll("style")].map((style) => sheet(style.textContent));
  smalls = slides.map(({ slide }, place) => smallOf(slide, place, styles));
  row.replaceChildren(...smalls);
};

const set = () => {
  const host = document.querySelector("[data-slides]");
  deck = host.shadowRoot;
  stage = document.createElement("main");
  row = document.createElement("nav");
  // The deck's style can move the element it stands in, and never this one.
  frame = document.createElement("div");
  read();
  host.before(stage);
  stage.append(frame);
  frame.append(host);
  stage.after(row);
  new ResizeObserver(fit).observe(stage);
  fit();
  go(0);
};

const turns = { ArrowRight: 1, ArrowDown: 1, PageDown: 1, " ": 1, ArrowLeft: -1, ArrowUp: -1, PageUp: -1 };
addEventListener("keydown", (event) => {
  if (!event.isTrusted || event.metaKey || event.ctrlKey || event.altKey) return;
  // A key pressed in words that are being typed belongs to them.
  if (event.composedPath()[0].isContentEditable) return;
  if (event.key === "Home") go(0);
  else if (event.key === "End") go(slides.length - 1);
  // A space on a small slide presses it.
  else if (event.key in turns && !(event.key === " " && !presents())) go(shown + turns[event.key]);
  else return;
  event.preventDefault();
}, true);
addEventListener("click", (event) => {
  if (event.isTrusted && presents()) go(shown + 1);
}, true);
addEventListener("DOMContentLoaded", set);

return {
  // Goes to a slide, counted from 1.
  show: (number) => go(Number(number) - 1),
  // Puts another version of the slides in place. The slide that was shown
  // stays, or the one in its place when it is gone. The text is the app's own
  // page, as the first one was.
  fill: (text) => {
    const id = slides[shown].slide.dataset.part;
    const drawn = new DOMParser().parseFromString(text, "text/html");
    deck.replaceChildren(drawn.querySelector("[data-slides] template").content);
    read();
    const same = slides.findIndex(({ slide }) => slide.dataset.part === id);
    go(same < 0 ? shown : same);
  },
  // Gives the slide that is shown, the frame it stands in, what holds that,
  // and the row of small slides.
  parts: () => ({ slide: slides[shown].slide, frame, stage, row }),
  // Runs this each time a slide is shown.
  follow: (run) => { turned.push(run); },
  // Goes to the slide that is this part, or holds it.
  reveal: (part) => {
    const place = slides.findIndex(({ slide }) =>
      [slide, ...slide.querySelectorAll("[data-part]")].some((each) => each.dataset.part === part));
    if (place >= 0 && place !== shown) go(place);
  },
  // Leaves only the slide on the page.
  present: () => {
    document.documentElement.setAttribute("data-presents", "");
    fit();
  },
};
