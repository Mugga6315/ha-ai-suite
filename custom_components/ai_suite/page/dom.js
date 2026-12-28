// Building the page's elements. Text always goes in as a text node: a rule can never bring markup of its own.

export const INTEGRATION = "/config/integrations/integration/ai_suite";

/** An element: `on*` are listeners, `key` finds it again after a new rendering, true and false are bare attributes. */
export function element(tag, properties = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(properties)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "key") node.dataset.key = value;
    else if (name === "checked" || name === "value") node[name] = value;
    else if (value === true) node.setAttribute(name, "");
    else if (value !== false && value !== undefined) node.setAttribute(name, value);
  }
  node.append(...children.flat().filter((child) => child || child === 0));
  return node;
}

export function button(label, onclick, { look = "plain", ...properties } = {}) {
  return element("button", { type: "button", class: `button ${look}`, onclick, ...properties }, label);
}

export function icon(name) {
  return element("ha-icon", { icon: `mdi:${name}`, "aria-hidden": "true" });
}

/** The text with its invisible characters (zero width, direction marks) named: the user sees all he decides on. */
export function visible(text) {
  return text.replace(/[\p{Cc}\p{Cf}\p{Co}]/gu, (character) => {
    const code = character.codePointAt(0).toString(16).toUpperCase().padStart(4, "0");
    return `[U+${code}]`;
  });
}

export function ruleText(rule) {
  return element("span", { class: "rule", dir: "auto", lang: "" }, visible(rule));
}

export function count(number, one, several) {
  return `${number} ${number === 1 ? one : several}`;
}

/** Whether the nightly check says the rule in use may be wrong; the reason may be empty. */
export const isQuestioned = ({ questioned }) => questioned !== null;

/** Whether the user was never asked about the rule in use. */
export const isUnasked = ({ asked }) => !asked;
