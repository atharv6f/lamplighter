// Says where everything on each slide is, and what is wrong with it. The
// service checks a deck with this before a chat says it is done, and makes
// the PowerPoint file from it. The page is 1920 by 1080, with every slide
// under the one before. The result is JSON text, and the service reads it as
// text from outside. It counts on the charts being drawn.
const WIDTH = 1920, HEIGHT = 1080;
const SMALLEST = 24;
const round = (number) => Math.round(number * 100) / 100;

// Colors, each as red, green and blue up to 255 and how solid it is. A page may
// name one in many ways, so the browser turns all but the plainest into one.
const probe = document.createElement("i");
const known = new Map();
const color = (text) => {
  if (!known.has(text)) {
    probe.style.color = `color-mix(in srgb, ${text} 100%, transparent)`;
    const plainest = /^rgba?\(/.test(text) ? text : getComputedStyle(probe).color;
    const numbers = plainest.replace(/^color\(srgb/, "").match(/-?[\d.]+(e-?\d+)?/g)?.map(Number) ?? [0, 0, 0, 0];
    if (plainest.startsWith("color(")) for (let i = 0; i < 3; i++) numbers[i] *= 255;
    known.set(text, [...numbers.slice(0, 3), numbers[3] ?? 1]);
  }
  return known.get(text);
};
const faded = ([r, g, b, a], by) => [r, g, b, a * by];
const over = (top, under) => {
  const a = top[3] + under[3] * (1 - top[3]);
  return [...[0, 1, 2].map((i) => (a ? (top[i] * top[3] + under[i] * under[3] * (1 - top[3])) / a : 0)), a];
};
const hex = (rgb) =>
  rgb.map((v) => Math.min(255, Math.max(0, Math.round(v))).toString(16).padStart(2, "0")).join("");
const light = (rgb) => {
  const [r, g, b] = rgb.map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (one, other) => {
  const [dark, bright] = [light(one), light(other)].sort((a, b) => a - b);
  return (bright + 0.05) / (dark + 0.05);
};
const parents = function* (element) {
  for (let each = element; each; each = each.parentElement) yield each;
};
// How see-through an element is, with everything that holds it up to `end`.
const fade = (element, end) => {
  let all = 1;
  for (const each of parents(element)) {
    if (each === end) break;
    all *= Number(getComputedStyle(each).opacity);
  }
  return all;
};
// The colors a background paints: its plain color, or each stop of a gradient.
const paints = (element) => {
  const style = getComputedStyle(element);
  const stops = style.backgroundImage.match(/(rgba?|hsla?|color|oklch|oklab|lab|lch)\([^()]*\)/g);
  return stops ? stops.map(color) : [color(style.backgroundColor)];
};
const mean = (colors) => [0, 1, 2, 3].map((i) => colors.reduce((sum, each) => sum + each[i], 0) / colors.length);
const WHITE = [255, 255, 255, 1], NOTHING = [0, 0, 0, 0];
// What is seen where a color lies on a stack of elements, the front one first:
// every color it can be there, since a gradient has more than one. What an
// element holds is mixed first and fades with it.
const seen = (top, element, stack, paintsOf = paints) => {
  let looks = [top], at = element;
  for (const under of stack) {
    let holder = at;
    while (!holder.contains(under)) holder = holder.parentElement;
    const own = paintsOf(under).map((each) => faded(each, fade(under, holder)));
    const by = fade(at, holder);
    looks = looks.flatMap((look) => own.map((each) => over(faded(look, by), each))).slice(0, 16);
    at = holder;
  }
  return looks.map((look) => over(faded(look, fade(at)), WHITE));
};
const oneColor = (top, element) => hex(seen(top, element, [...parents(element)], (each) => [mean(paints(each))])[0].slice(0, 3));
const plain = (text, element) => (color(text)[3] === 0 ? null : oneColor(color(text), element));

// Where an element stands from back to front: the layers that hold it, from
// the outside in, and then its place in the text.
const layersOf = (element, place) => {
  const layers = [[0, 0, place]];
  for (const each of parents(element)) {
    const style = getComputedStyle(each), index = Number(style.zIndex) || 0;
    const inGrid = each.parentElement && /flex|grid/.test(getComputedStyle(each.parentElement).display);
    if (style.position !== "static" || Number(style.opacity) < 1 || style.transform !== "none" || style.translate !== "none" || (inGrid && style.zIndex !== "auto"))
      layers.unshift([index, 1, order.get(each)]);
  }
  return layers;
};
const order = new Map();
const isBehind = (one, other) => {
  for (let i = 0; i < Math.min(one.length, other.length); i++)
    for (let j = 0; j < 3; j++) if (one[i][j] !== other[i][j]) return one[i][j] - other[i][j];
  return one.length - other.length;
};

const measureSlide = (slide) => {
  const origin = slide.getBoundingClientRect();
  const drawn = [], faults = [], inked = [];
  [slide, ...slide.querySelectorAll("*")].forEach((each, place) => order.set(each, place));
  const put = (element, item) => drawn.push({ item, layers: layersOf(element, order.get(element)) });
  const spotOf = (rect) => ({ x: round(rect.left - origin.left), y: round(rect.top - origin.top), width: round(rect.width), height: round(rect.height) });
  const wordsOf = (element) => element.textContent.trim().replace(/\s+/g, " ").match(/^.{0,40}/u)[0];
  const partOf = (element) => element.closest("[data-part]").dataset.part;
  const fault = (kind, element, more = {}) =>
    faults.push({ kind, part_id: partOf(element), words: wordsOf(element), ...more });

  // The rectangle round the letters of some nodes, not round their boxes.
  const inkOf = (nodes) => {
    const rects = nodes.flatMap((node) => {
      const range = document.createRange();
      range.selectNodeContents(node);
      return [...range.getClientRects()].filter((rect) => rect.width > 0);
    });
    if (!rects.length) return null;
    const left = Math.min(...rects.map((r) => r.left)), top = Math.min(...rects.map((r) => r.top));
    const right = Math.max(...rects.map((r) => r.right)), bottom = Math.max(...rects.map((r) => r.bottom));
    return new DOMRect(left, top, right - left, bottom - top);
  };
  const isInline = (element) => getComputedStyle(element).display === "inline" || element.tagName === "BR";
  const asShown = (text, style) => {
    if (style.textTransform === "uppercase") return text.toUpperCase();
    if (style.textTransform === "lowercase") return text.toLowerCase();
    return style.textTransform === "capitalize" ? text.replace(/(^|\s)\S/g, (first) => first.toUpperCase()) : text;
  };
  const runsOf = (nodes) => {
    const runs = [];
    let ended = false;
    const add = (node) => {
      if (node.nodeType === Node.TEXT_NODE) {
        const parent = node.parentElement, style = getComputedStyle(parent);
        const text = asShown(node.textContent.replace(/\s+/g, " "), style);
        if (!text || (ended && !text.trim())) return;
        // Two blocks in one item stand on lines of their own.
        if (ended && runs.length && runs.at(-1).text !== "\n") runs.push({ ...runs.at(-1), text: "\n" });
        ended = false;
        runs.push({
          text, size: round(parseFloat(style.fontSize)), bold: Number(style.fontWeight) >= 600,
          italic: style.fontStyle !== "normal", color: plain(style.color, parent) ?? oneColor(NOTHING, parent),
          font: style.fontFamily.split(",")[0].replace(/["']/g, "").trim(), spacing: round(parseFloat(style.letterSpacing) || 0),
        });
      } else if (node.tagName === "BR") {
        runs.push({ ...(runs.at(-1) ?? { size: 0, bold: false, italic: false, color: "000000", font: "", spacing: 0 }), text: "\n" });
      } else {
        ended ||= !isInline(node);
        node.childNodes.forEach(add);
        ended ||= !isInline(node);
      }
    };
    nodes.forEach(add);
    while (runs.length && !runs[0].text.trim()) runs.shift();
    while (runs.length && !runs.at(-1).text.trim()) runs.pop();
    if (runs.length) {
      runs[0].text = runs[0].text.trimStart();
      runs.at(-1).text = runs.at(-1).text.trimEnd();
    }
    return runs;
  };
  const lineOf = (element) => {
    const style = getComputedStyle(element);
    return round(parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.2);
  };
  const alignOf = (style) => {
    const left = style.direction !== "rtl";
    const named = { center: "center", right: "right", end: left ? "right" : "left", start: left ? "left" : "right" };
    return named[style.textAlign] ?? "left";
  };
  const contentOf = (element) => {
    const rect = element.getBoundingClientRect(), style = getComputedStyle(element);
    const side = (name) => parseFloat(style[`padding${name}`]) + parseFloat(style[`border${name}Width`]);
    return { left: rect.left + side("Left"), width: rect.width - side("Left") - side("Right") };
  };

  // What a file needs drawn behind the words: a fill, an even outline, or a
  // line on one side.
  const addShapes = (element) => {
    const style = getComputedStyle(element), rect = element.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const fill = mean(paints(element))[3] ? oneColor(NOTHING, element) : null;
    const sides = ["Top", "Right", "Bottom", "Left"].map((name) => ({
      name, width: style[`border${name}Style`] === "none" ? 0 : parseFloat(style[`border${name}Width`]), color: style[`border${name}Color`],
    }));
    const even = sides[0].width > 0 && sides.every((side) => side.width === sides[0].width && side.color === sides[0].color);
    const edge = even ? plain(sides[0].color, element) : null;
    const corner = style.borderTopLeftRadius;
    const radius = corner.endsWith("%") ? (parseFloat(corner) / 100) * Math.min(rect.width, rect.height) : parseFloat(corner) || 0;
    if (fill || edge) put(element, { is: "shape", spot: spotOf(rect), fill, edge, edge_width: even ? sides[0].width : 0, corner: round(radius) });
    if (even) return;
    for (const side of sides.filter((each) => each.width > 0 && plain(each.color, element))) {
      const across = side.name === "Top" || side.name === "Bottom";
      const line = new DOMRect(
        side.name === "Right" ? rect.right - side.width : rect.left, side.name === "Bottom" ? rect.bottom - side.width : rect.top,
        across ? rect.width : side.width, across ? side.width : rect.height);
      put(element, { is: "shape", spot: spotOf(line), fill: plain(side.color, element), edge: null, edge_width: 0, corner: 0 });
    }
  };

  const addText = (element, nodes, ownBox) => {
    const ink = inkOf(nodes), runs = runsOf(nodes);
    if (!ink || !runs.length) return;
    const style = getComputedStyle(element), content = contentOf(element);
    // Words that stand in a flex box by themselves are where their letters are.
    const across = ownBox ? { left: content.left, width: content.width } : { left: ink.left, width: ink.width };
    put(element, {
      is: "text", part_id: partOf(element), heading: /^H[123]$/.test(element.tagName), align: ownBox ? alignOf(style) : "left",
      spot: spotOf(new DOMRect(across.left, ink.top, across.width, ink.height)), ink: round(ink.width), line: lineOf(element), runs,
    });
  };
  const addList = (list) => {
    const entries = [...list.children], inks = entries.map((entry) => inkOf([entry]));
    const box = list.getBoundingClientRect(), first = inks.find(Boolean);
    if (!first) return;
    put(list, {
      is: "list", part_id: partOf(list), numbered: list.tagName === "OL", line: lineOf(entries[0]), indent: round(Math.max(0, first.left - box.left)),
      spot: spotOf(new DOMRect(box.left, first.top, box.width, inkOf([list]).height)),
      items: entries.map((entry, i) => ({ runs: runsOf([...entry.childNodes]), gap: inks[i] && inks[i + 1] ? round(Math.max(0, inks[i + 1].top - inks[i].bottom)) : 0 })),
    });
  };
  const addTable = (table) => {
    const rows = [...table.rows], taken = new Set(), cells = [], widths = [];
    if (!rows.some((row) => row.cells.length)) return;
    rows.forEach((row, r) => {
      let c = 0;
      for (const cell of row.cells) {
        while (taken.has(`${r},${c}`)) c++;
        for (let i = 0; i < cell.rowSpan; i++) for (let j = 0; j < cell.colSpan; j++) taken.add(`${r + i},${c + j}`);
        const style = getComputedStyle(cell), rule = parseFloat(style.borderBottomWidth);
        const painted = [cell, row, row.parentElement].some((each) => mean(paints(each))[3]);
        if (cell.colSpan === 1) widths[c] = Math.max(widths[c] ?? 0, cell.getBoundingClientRect().width);
        // The line under a row may be written on the row and not on its cells.
        const below = rule ? style : getComputedStyle(row), wide = parseFloat(below.borderBottomWidth);
        cells.push({
          row: r, column: c, row_span: Math.min(cell.rowSpan, rows.length - r), column_span: cell.colSpan, align: alignOf(style),
          fill: painted ? oneColor(NOTHING, cell) : null,
          rule: wide && below.borderBottomStyle !== "none" ? plain(below.borderBottomColor, cell) : null, rule_width: round(wide || 0),
          padding: [round(parseFloat(style.paddingLeft)), round(parseFloat(style.paddingRight))], runs: runsOf([...cell.childNodes]),
        });
        c += cell.colSpan;
      }
    });
    const count = Math.max(0, ...cells.map((cell) => cell.column + cell.column_span));
    const columns = Array.from({ length: count }, (_, c) => round(widths[c] ?? table.getBoundingClientRect().width / count));
    put(table, { is: "table", part_id: partOf(table), spot: spotOf(table.getBoundingClientRect()), columns, rows: rows.map((row) => round(row.getBoundingClientRect().height)), cells });
  };
  const addChart = (chart) => {
    const style = getComputedStyle(chart);
    put(chart, {
      is: "chart", part_id: partOf(chart), spot: spotOf(chart.getBoundingClientRect()), kind: chart.getAttribute("type") ?? "", data: chart.getAttribute("data") ?? "",
      color: plain(style.color, chart) ?? "000000", label_color: plain(getComputedStyle(chart.parentElement).color, chart) ?? "000000",
      label_size: round(Number(chart.dataset.labelSize) || parseFloat(style.fontSize)), label_font: style.fontFamily.split(",")[0].replace(/["']/g, "").trim(),
    });
    if (!chart.firstChild) fault("off_slide", chart);
  };

  const walk = (element) => {
    const style = getComputedStyle(element);
    if (style.display === "none" || style.visibility === "hidden") return;
    if (element !== slide) addShapes(element);
    if (element.tagName === "TABLE") return addTable(element);
    if (element.tagName === "X-CHART") return addChart(element);
    if (/^[UO]L$/.test(element.tagName) && style.listStyleType !== "none" && [...element.children].every((each) => getComputedStyle(each).display === "list-item")) return addList(element);
    const spread = /flex|grid/.test(style.display), children = [...element.childNodes];
    const shown = children.filter((node) => node.nodeType === Node.ELEMENT_NODE || node.textContent.trim());
    if (element !== slide && !spread && shown.length && shown.every((node) => node.nodeType === Node.TEXT_NODE || isInline(node))) {
      for (const inner of element.querySelectorAll("*")) addShapes(inner);
      return addText(element, children, true);
    }
    for (const node of shown) {
      if (node.nodeType === Node.TEXT_NODE) addText(element, [node], false);
      else walk(node);
    }
  };
  walk(slide);

  // What is wrong. Every piece of text is looked at by itself.
  const bounds = { left: origin.left - 1, top: origin.top - 1, right: origin.right + 1, bottom: origin.bottom + 1 };
  const leaves = (rect, area) => rect.left < area.left || rect.top < area.top || rect.right > area.right || rect.bottom > area.bottom;
  const grown = (rect, by) => ({ left: rect.left - by, top: rect.top - by, right: rect.right + by, bottom: rect.bottom + by });
  const walker = document.createTreeWalker(slide, NodeFilter.SHOW_TEXT);
  for (let node; (node = walker.nextNode()); ) {
    const parent = node.parentElement, ink = node.textContent.trim() && parent.closest("[data-part]") !== slide ? inkOf([node]) : null;
    if (!ink) continue;
    const style = getComputedStyle(parent), size = parseFloat(style.fontSize), inChart = parent.closest("x-chart");
    if (style.visibility === "hidden") continue;
    // The browser gives a line of letters some room above and below them, more
    // for some fonts, so that much may stand over the slide's edge.
    const room = size * 0.2, edges = { ...bounds, top: bounds.top - room, bottom: bounds.bottom + room };
    if (leaves(ink, edges)) fault("off_slide", parent);
    else {
      // The nearest block with a color or an edge is where the words belong.
      const block = [...parents(parent)].find((each) => {
        const own = getComputedStyle(each);
        return each !== slide && slide.contains(each) && !isInline(each) && !each.closest("svg") && (mean(paints(each))[3] > 0 || own.overflow !== "visible" || (parseFloat(own.borderTopWidth) > 0 && parseFloat(own.borderLeftWidth) > 0));
      });
      // Letters may stand a little out of their line, so a small part is let go.
      if (block && leaves(ink, grown(block.getBoundingClientRect(), Math.max(2, room)))) fault("cut_off", parent);
    }
    if (size < (inChart ? 20 : SMALLEST)) fault("small", parent, { needs: SMALLEST });
    inked.push({ part: partOf(parent), element: parent, ink });
    // The middle of the first line, since between two lines there may be nothing.
    const range = document.createRange();
    range.selectNodeContents(node);
    const line = [...range.getClientRects()].find((rect) => rect.width > 0);
    const [x, y] = [line.left + line.width / 2, line.top + line.height / 2];
    const stack = slide.getRootNode().elementsFromPoint(x, y).filter((each) => slide.contains(each));
    const own = stack.indexOf(parent);
    const hides = (each) => !parent.contains(each) && !each.closest("svg") && Math.max(...paints(each).map((paint) => paint[3])) * fade(each) >= 0.5;
    if (stack.slice(0, Math.max(own, 0)).some(hides)) {
      fault("covered", parent);
      continue;
    }
    const behind = own < 0 ? [...parents(parent)] : stack.slice(own);
    const letters = inChart ? color(parent.getAttribute("fill") ?? style.fill) : color(style.color);
    const grounds = seen(NOTHING, parent, behind), inks = seen(letters, parent, behind);
    const needs = size >= 48 || (size >= 37 && Number(style.fontWeight) >= 600) ? 3 : 4.5;
    const worst = grounds.map((ground, i) => {
      return { color: `#${hex(inks[i].slice(0, 3))}`, behind: `#${hex(ground.slice(0, 3))}`, contrast: contrast(inks[i], ground) };
    }).sort((a, b) => a.contrast - b.contrast)[0];
    if (worst.contrast < needs - 0.05) fault("unreadable", parent, { ...worst, contrast: Math.round(worst.contrast * 10) / 10, needs });
  }
  for (const box of slide.querySelectorAll("table, x-chart")) {
    const rect = box.getBoundingClientRect();
    if (leaves(rect, bounds)) fault("off_slide", box);
    inked.push({ part: partOf(box), element: box, ink: rect });
  }
  inked.forEach((one, i) => {
    for (const other of inked.slice(i + 1)) {
      if (one.part === other.part) continue;
      const wide = Math.min(one.ink.right, other.ink.right) - Math.max(one.ink.left, other.ink.left);
      const high = Math.min(one.ink.bottom, other.ink.bottom) - Math.max(one.ink.top, other.ink.top);
      // Lines set close touch by a little without anyone seeing it.
      const least = Math.min(one.ink.height, other.ink.height) * 0.25;
      if (wide > 8 && high > Math.max(8, least)) fault("overlap", other.element, { behind: wordsOf(one.element) });
    }
  });
  const once = new Map(faults.map((each) => [`${each.kind} ${each.part_id} ${each.kind === "overlap" ? each.behind : each.words}`, each]));
  return { part_id: slide.dataset.part, background: hex(over(mean(paints(slide)), WHITE).slice(0, 3)), items: drawn.sort((a, b) => isBehind(a.layers, b.layers)).map((each) => each.item), faults: [...once.values()] };
};

return {
  // How many slides there are.
  count: () => String(document.querySelector("[data-slides]").shadowRoot.querySelectorAll("section").length),
  slides: async () => {
    // The app gives the page its size a moment after it opens it, and stops
    // waiting itself when that never happens.
    while (innerWidth < WIDTH || innerHeight < HEIGHT) await new Promise((next) => setTimeout(next, 20));
    const deck = document.querySelector("[data-slides]").shadowRoot;
    document.body.append(probe);
    const slides = [...deck.querySelectorAll("section")].map((slide) => {
      // What lies under a word is only known for a place on the screen.
      slide.scrollIntoView({ block: "start", behavior: "instant" });
      return measureSlide(slide);
    });
    probe.remove();
    return JSON.stringify({ slides });
  },
};
