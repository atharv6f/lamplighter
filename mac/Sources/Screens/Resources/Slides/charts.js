// Draws every chart of a deck from its own numbers. It runs first, before a
// slide is shown or measured. A name in a chart can come from a website, so
// text goes in as text and never as markup.
(() => {
  const SVG = "http://www.w3.org/2000/svg";
  const make = (name, attributes, text) => {
    const element = document.createElementNS(SVG, name);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
    if (text !== undefined) element.textContent = text;
    return element;
  };
  const pointsOf = (data) =>
    data.split(";").map((point) => point.trim()).filter(Boolean).map((point) => {
      const comma = point.lastIndexOf(",");
      return { name: point.slice(0, comma).trim(), value: Number(point.slice(comma + 1)) };
    });

  const draw = (chart) => {
    const points = pointsOf(chart.getAttribute("data") ?? "");
    const kind = chart.getAttribute("type");
    const width = chart.clientWidth, height = chart.clientHeight;
    const usable = points.length > 1 && points.every((point) => Number.isFinite(point.value));
    if (!usable || !width || !height) return;
    const style = getComputedStyle(chart);
    const labelColor = getComputedStyle(chart.parentElement).color;
    const pitch = width / points.length;
    const labels = points.map((point) => point.value.toLocaleString("en-US"));
    const pen = document.createElement("canvas").getContext("2d");
    const widest = (size) => {
      pen.font = `${size}px ${style.fontFamily}`;
      const words = [...labels, ...points.map((point) => point.name)];
      return Math.max(...words.map((word) => pen.measureText(word).width));
    };
    // Long names get smaller letters, so that two never run together.
    const asked = parseFloat(style.fontSize);
    const size = Math.min(asked, (asked * pitch * 0.94) / widest(asked));
    const top = size * 1.8, bottom = height - size * 1.8;
    const high = Math.max(0, ...points.map((point) => point.value));
    const low = Math.min(0, ...points.map((point) => point.value));
    // Room for the number under a bar that goes down.
    const floor = low < 0 ? bottom - size * 1.4 : bottom;
    const y = (value) => floor - ((value - low) / (high - low || 1)) * (floor - top);
    const middle = (place) => (place + 0.5) * pitch;

    const svg = make("svg", { width, height, style: "display:block;overflow:visible" });
    if (kind === "line") {
      const path = points.map((point, place) => `${middle(place)} ${y(point.value)}`).join("L");
      svg.append(make("path", { fill: "none", stroke: style.color, "stroke-width": 6, "stroke-linejoin": "round", d: `M${path}` }));
    }
    points.forEach((point, place) => {
      const at = y(point.value);
      if (kind === "line") {
        svg.append(make("circle", { r: 9, fill: style.color, cx: middle(place), cy: at }));
      } else {
        const from = Math.min(at, y(0));
        svg.append(make("rect", { fill: style.color, rx: 4, x: (place + 0.2) * pitch, width: pitch * 0.6, y: from, height: Math.abs(at - y(0)) }));
      }
      const letters = { fill: labelColor, "font-size": size, "text-anchor": "middle", x: middle(place) };
      const under = kind === "bar" && point.value < 0;
      svg.append(make("text", { ...letters, y: under ? at + size * 1.1 : at - size * 0.6 }, labels[place]));
      svg.append(make("text", { ...letters, y: height - size * 0.4 }, point.name));
    });
    chart.replaceChildren(svg);
    chart.dataset.labelSize = String(size);
  };

  for (const host of document.querySelectorAll("[data-slides]")) {
    host.shadowRoot?.querySelectorAll("x-chart").forEach(draw);
  }
})();
