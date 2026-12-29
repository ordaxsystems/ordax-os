// The parts every page of Settings, System, Account and Store is made of.
// They only draw: data, words and what a control does stay with each app.
const SVG = "http://www.w3.org/2000/svg";
const RADIUS = 42;
const LENGTH = 2 * Math.PI * RADIUS;

export function createPageKit(documentObject) {
  const node = (tag, className, text) => {
    const element = documentObject.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  };

  /** data: { systemManualUpdate: "" } becomes the attribute its click reads. */
  const button = (label, { data = {}, primary = false, disabled = false, title = "" } = {}) => {
    const element = node("button", primary ? "ordax-page-action ordax-page-action-primary" : "ordax-page-action", label);
    element.type = "button";
    element.disabled = disabled;
    if (title) element.title = title;
    Object.assign(element.dataset, data);
    return element;
  };

  /** The one thing the page has to say, beside the ring. state: ok | working | attention. */
  const status = ({ state, title, detail = "", notes = [], action = null }) => {
    const section = node("section", "ordax-page-status");
    section.dataset.state = state;
    const ring = node("span", "ordax-page-ring");
    ring.setAttribute("aria-hidden", "true");
    const copy = node("div", "ordax-page-status-copy");
    copy.setAttribute("aria-live", "polite");
    copy.append(node("strong", "", title));
    if (detail) copy.append(node("span", "", detail));
    for (const note of notes) copy.append(note);
    section.append(ring, copy);
    if (action) section.append(action);
    return section;
  };

  /** A round meter. progress: 0 to 1, or null when it was not measured. */
  const dial = ({ label, value, detail = "", progress = null, state = "ok" }) => {
    const item = node("article", "ordax-page-dial");
    item.dataset.state = state;
    const share = progress === null ? 0 : Math.min(1, Math.max(0, progress));
    const face = node("span", "ordax-page-dial-face");
    const drawing = documentObject.createElementNS(SVG, "svg");
    drawing.setAttribute("viewBox", "0 0 100 100");
    drawing.setAttribute("aria-hidden", "true");
    for (const part of ["track", "fill"]) {
      const circle = documentObject.createElementNS(SVG, "circle");
      circle.setAttribute("class", `ordax-page-dial-${part}`);
      for (const [name, at] of [["cx", 50], ["cy", 50], ["r", RADIUS]]) circle.setAttribute(name, String(at));
      if (part === "fill") circle.setAttribute("stroke-dasharray", `${share * LENGTH} ${LENGTH}`);
      drawing.append(circle);
    }
    if (progress !== null) {
      face.setAttribute("role", "meter");
      face.setAttribute("aria-label", label);
      face.setAttribute("aria-valuemin", "0");
      face.setAttribute("aria-valuemax", "100");
      face.setAttribute("aria-valuenow", String(Math.round(share * 100)));
      face.setAttribute("aria-valuetext", value);
    }
    face.append(drawing, node("strong", "", value));
    item.append(face, node("span", "ordax-page-dial-label", label));
    if (detail) item.append(node("small", "", detail));
    return item;
  };
  const dials = (label, items) => {
    const section = node("section", "ordax-page-dials");
    section.setAttribute("aria-label", label);
    section.append(...items.map(dial));
    return section;
  };

  /** One of a few: every option in sight, the chosen one filled. */
  const choice = (label, { selected = false, radio = false, title = "", data = {}, disabled = false } = {}) => {
    const element = node("button", "ordax-page-choice");
    element.type = "button";
    element.disabled = disabled;
    if (title) element.title = title;
    Object.assign(element.dataset, data, { selected: String(selected) });
    if (radio) {
      element.setAttribute("role", "radio");
      element.setAttribute("aria-checked", String(selected));
      element.tabIndex = selected ? 0 : -1;
    } else element.setAttribute("aria-pressed", String(selected));
    element.append(node("span", "", label));
    return element;
  };
  const choices = (label, items, { radio = false, tiles = false } = {}) => {
    const element = node("div", tiles ? "ordax-page-choices ordax-page-choices-tiles" : "ordax-page-choices");
    element.setAttribute("role", radio ? "radiogroup" : "group");
    element.setAttribute("aria-label", label);
    element.append(...items);
    return element;
  };
  /** A small picture of the desktop in a light or dark theme. */
  const preview = (scheme) => {
    const element = node("span", "ordax-page-preview");
    element.dataset.scheme = scheme;
    element.setAttribute("aria-hidden", "true");
    element.append(node("i", ""), node("b", ""), node("u", ""));
    return element;
  };
  /** Named by what it switches; label says, as a tip, what pressing it does. */
  const toggle = ({ on, name, label, data = {}, disabled = false }) => {
    const element = node("button", "ordax-page-switch");
    element.type = "button";
    element.disabled = disabled;
    element.setAttribute("aria-pressed", String(on));
    element.setAttribute("aria-label", name);
    element.title = label;
    Object.assign(element.dataset, data);
    return element;
  };
  /** Wi-Fi strength, from the dBm the radio reports. */
  const bars = (dbm) => {
    const element = node("span", "ordax-page-bars");
    element.setAttribute("aria-hidden", "true");
    element.dataset.level = String(dbm >= -55 ? 4 : dbm >= -67 ? 3 : dbm >= -78 ? 2 : 1);
    for (let index = 0; index < 4; index += 1) element.append(node("i", ""));
    return element;
  };

  /** What it is on the left; its value or its control on the right. */
  const row = ({ label, detail = "", value = null, control = null, data = {} }) => {
    const item = node("div", "ordax-page-row");
    Object.assign(item.dataset, data);
    const copy = node("div", "ordax-page-row-copy");
    copy.append(node("strong", "", label));
    if (detail) copy.append(node("small", "", detail));
    item.append(copy);
    if (value !== null) item.append(node("span", "ordax-page-row-value", value));
    if (control) item.append(control);
    return item;
  };
  const group = (title, items, { action = null, className = "" } = {}) => {
    const section = node("section", `ordax-page-group ${className}`.trim());
    if (title) {
      const heading = node("div", "ordax-page-group-heading");
      heading.append(node("h4", "", title));
      if (action) heading.append(action);
      section.append(heading);
    }
    const body = node("div", "ordax-page-rows");
    body.append(...items);
    section.append(body);
    return section;
  };
  const columns = (...parts) => {
    const element = node("div", "ordax-page-columns");
    element.append(...parts);
    return element;
  };

  /** Numbers and codes for support: there, but never in the way. */
  const details = (title, parts) => {
    const element = node("details", "ordax-page-details ordax-system-technical");
    element.append(node("summary", "", title), ...parts);
    return element;
  };
  const facts = (entries) => {
    const list = node("dl", "ordax-page-facts");
    for (const [label, value] of entries) {
      const item = node("div", "");
      item.append(node("dt", "", label), node("dd", "", value));
      list.append(item);
    }
    return list;
  };

  return Object.freeze({ node, button, status, dials, choice, choices, preview, toggle, bars, row, group, columns, details, facts });
}
