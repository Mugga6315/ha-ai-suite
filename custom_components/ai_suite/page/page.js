// The page of the learned rules. The server decides what counts and what fits; the page shows it and sends answers.

import { askMerge, askRemoval, askWording } from "./dialogs.js";
import { INTEGRATION, button, element, icon, isQuestioned, isUnasked } from "./dom.js";
import { inUseList, problem, rejectedList, suggestedList } from "./lists.js";
import { STYLE } from "./style.js";

const LISTS = { suggested: suggestedList, "in-use": inUseList, rejected: rejectedList };
const REFUSALS = {
  changed: "This was decided or changed somewhere else in the meantime, so nothing was done. The page shows the rules as they are now.",
  no_room: "There is no room for it, so nothing was changed. Merge or remove rules in use first, or make this one shorter.",
  in_use: "Another rule in use already says exactly this, so nothing was changed.",
  empty: "The rule is empty. Write what the assistant should do.",
  too_long: "The rule is too long. Shorten it.",
  unavailable: "The rules cannot be reached right now, so nothing was changed.",
  failed: "The answer could not be saved completely. The page shows the rules as they are now; the Home Assistant log says why.",
};
const NO_ANSWER = "Home Assistant did not answer. The page shows what it knows; load it again to see whether this was saved.";

function createPage(host) {
  const root = host.attachShadow({ mode: "open" });
  const main = element("main");
  const header = element("header");
  const selection = element("div", { class: "selection", role: "region", "aria-label": "Selected rules" });
  const view = { search: "", filter: undefined, selected: new Set(), open: new Set() };
  let hass;
  let route;
  let rules; // as the server told them last: `status` "ok" with the lists, or why there are none
  let firstTab;
  let failure;
  let busy = false;
  let opener; // what the keyboard was on when a dialog opened

  root.append(element("style", {}, STYLE), header, main);

  const path = () => route?.prefix ?? "/ai_suite";
  const tab = () => {
    const named = route?.path?.replace(/^\/|\/$/g, "");
    return named in LISTS ? named : firstTab;
  };
  const format = {
    day: (day) =>
      new Intl.DateTimeFormat(hass.locale?.language, { dateStyle: "medium", timeZone: "UTC" }).format(new Date(`${day}T00:00:00Z`)),
    number: (number) => new Intl.NumberFormat(hass.locale?.language).format(number),
  };

  function show(answer) {
    const same = JSON.stringify(answer) === JSON.stringify(rules);
    rules = answer;
    if (rules.status === "ok") {
      const inUse = new Set(rules.in_use.map(({ rule }) => rule));
      for (const names of [view.selected, view.open]) names.forEach((rule) => inUse.has(rule) || names.delete(rule));
      const asks = rules.suggested.length > 0 || rules.in_use.some(isQuestioned);
      const unasked = rules.in_use.some(isUnasked);
      firstTab ??= !asks && unasked ? "in-use" : "suggested";
      if (view.filter === "unasked" && !unasked) view.filter = undefined;
      if (view.filter === "unread" && rules.in_use.every((rule) => rule.read)) view.filter = undefined;
    }
    if (!same) render();
  }

  async function load() {
    try {
      show(await hass.callWS({ type: "ai_suite/rules" }));
    } catch {
      show({ status: "lost" });
    }
  }

  /** Sends an answer, shows the rules after it and says that it is `done`. Gives what went wrong, or nothing. */
  async function send(answer, fields, done) {
    if (busy) return "The answer before this one is still being saved. Try again in a moment.";
    busy = true;
    try {
      const after = await hass.callWS({ type: `ai_suite/rules/${answer}`, ...fields });
      fail(undefined);
      show(after);
      tell(done);
      return undefined;
    } catch (error) {
      await load();
      return REFUSALS[error?.code] ?? NO_ANSWER;
    } finally {
      busy = false;
    }
  }

  function tell(message) {
    host.dispatchEvent(new CustomEvent("hass-notification", { bubbles: true, composed: true, detail: { message } }));
  }

  /** What went wrong last, on the page until an answer succeeds or the list changes. */
  function fail(wrong) {
    if (failure === wrong) return;
    failure = wrong;
    render();
  }

  /** An answer given on the page itself; whether it was carried out. */
  async function act(answer, fields, done) {
    const wrong = await send(answer, fields, done);
    if (wrong) complain(wrong);
    return !wrong;
  }

  function complain(wrong) {
    fail(wrong);
    tell(wrong); // the one on the page may be out of sight
  }

  /** An answer given in a dialog, which shows what went wrong itself. */
  function sender(answer, fields, done) {
    return (text) => send(answer, text === undefined ? fields : { ...fields, text }, done);
  }

  const page = {
    view,
    format,
    act,
    render,
    showSelection,
    get rules() {
      return rules;
    },
    get path() {
      return path();
    },
    editRule: ({ rule, accept = false }) =>
      openDialog(askWording, {
        rule,
        accept,
        limit: rules.max_rule_chars,
        confirm: accept ? sender("accept", { rule }, "The rule is in use now") : sender("replace", { rules: [rule] }, "Saved"),
      }),
    mergeRules: (names) =>
      openDialog(askMerge, {
        rules: names,
        limit: rules.max_rule_chars,
        confirm: sender("replace", { rules: names }, `${names.length} rules are one now`),
      }),
    removeRules: (names) =>
      openDialog(askRemoval, { rules: names, confirm: sender("remove", { rules: names }, "Removed. You find them under Rejected") }),
  };

  function openDialog(ask, question) {
    opener = root.activeElement?.dataset.key;
    ask(root, { ...question, complain });
  }

  function renderHeader() {
    const waiting = rules?.status === "ok" && {
      suggested: rules.suggested.length + rules.in_use.filter(isQuestioned).length,
      "in-use": rules.in_use.length,
      rejected: rules.rejected.length,
    };
    const labels = { suggested: "Suggested", "in-use": "In use", rejected: "Rejected" };
    header.replaceChildren(
      element(
        "div",
        { class: "title" },
        element("ha-menu-button"),
        element("h1", {}, "Learned rules"),
      ),
      waiting
        ? element(
            "nav",
            { "aria-label": "Lists" },
            Object.entries(labels).map(([name, label]) =>
              element(
                "a",
                { href: `${path()}/${name}`, "aria-current": tab() === name ? "page" : undefined, key: `tab ${name}` },
                label,
                element("span", { class: "number" }, String(waiting[name])),
              ),
            ),
          )
        : "",
      element("a", { href: INTEGRATION, class: "integration" }, icon("puzzle-outline"), element("span", {}, "AI Suite integration")),
      selection,
    );
  }

  function render() {
    const focused = root.activeElement?.dataset.key;
    renderHeader();
    if (!rules) main.replaceChildren(element("p", { class: "none", role: "status" }, "Loading…"));
    else if (rules.status !== "ok") main.replaceChildren(problem(rules.status, load));
    else {
      main.replaceChildren(
        ...[
          tab() !== "rejected" && element(
            "p",
            { class: "intro" },
            "When your assistant makes the same kind of mistake on several days, self-improvement suggests a rule against it. " +
              "Rules you accept are read before every request, so a wrong one harms every answer. " +
              "What you ask the assistant to remember is kept in Memory, not here.",
          ),
          failure && element("div", { class: "notice failed" }, icon("alert-circle-outline"), element("p", {}, failure)),
          ...LISTS[tab()](page),
        ].filter(Boolean),
      );
    }
    showSelection();
    if (focused && !root.querySelector("dialog")) refocus(focused);
  }

  /** The keyboard stays where it was; what is gone hands it to the list's heading. */
  function refocus(key = "heading") {
    const target = root.querySelector(`[data-key="${CSS.escape(key)}"]`) ?? root.querySelector('[data-key="heading"]');
    target?.focus({ preventScroll: true });
  }

  // Caught on its way down: a dialog's "close" does not bubble.
  root.addEventListener("close", () => refocus(opener), true);

  function showSelection() {
    const names = rules?.status === "ok" && tab() === "in-use" ? [...view.selected] : [];
    for (const tick of root.querySelectorAll("input[type=checkbox]")) {
      const chosen = tick.selects.filter((rule) => view.selected.has(rule)).length;
      tick.checked = chosen === tick.selects.length;
      tick.indeterminate = chosen > 0 && !tick.checked;
    }
    selection.hidden = names.length === 0;
    if (!names.length) return;
    const ordered = rules.in_use.filter(({ rule }) => view.selected.has(rule));
    const chosen = ordered.map(({ rule }) => rule);
    selection.replaceChildren(
      ...[
        button(icon("close"), clearSelection, { look: "round", "aria-label": "Clear selection", key: "clear selected" }),
        element("span", { role: "status" }, `${chosen.length} selected`),
        chosen.length > 1 && button("Merge", () => page.mergeRules(chosen), { key: "merge selected" }),
        ordered.some((rule) => isUnasked(rule) || isQuestioned(rule)) &&
          button("Keep", () => keepSelected(chosen), { key: "keep selected" }),
        button("Remove", () => page.removeRules(chosen), { key: "remove selected" }),
      ].filter(Boolean),
    );
  }

  async function keepSelected(chosen) {
    if (await act("keep", { rules: chosen }, "Kept")) clearSelection();
  }

  function clearSelection() {
    view.selected.clear();
    showSelection();
  }

  const refresh = () => {
    if (document.visibilityState === "visible" && hass && !busy && !root.querySelector("dialog")) load();
  };

  return {
    connect: () => document.addEventListener("visibilitychange", refresh),
    disconnect: () => document.removeEventListener("visibilitychange", refresh),
    setHass(next) {
      const first = !hass;
      hass = next;
      host.style.colorScheme = hass.themes?.darkMode ? "dark" : "light";
      if (first) load();
    },
    setRoute(next) {
      const before = tab();
      route = next;
      if (tab() !== before) {
        failure = undefined;
        window.scrollTo(0, 0);
      }
      render();
    },
  };
}

// Home Assistant sets its properties on a custom element, so this one class only hands them on.
class AiSuitePage extends HTMLElement {
  #page = createPage(this);

  connectedCallback() {
    this.lang = "en";
    this.#page.connect();
  }

  disconnectedCallback() {
    this.#page.disconnect();
  }

  set hass(hass) {
    this.#page.setHass(hass);
  }

  set route(route) {
    this.#page.setRoute(route);
  }
}

// Named after the files' digest in the address, so that an update of an open app shows the new page, not the old one.
customElements.define(`ai-suite-page-${new URL(import.meta.url).pathname.split("/").at(-2)}`, AiSuitePage);
