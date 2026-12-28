// The three lists of the page. Each gives elements for the rules as the server told them; `act` sends an answer.

import { INTEGRATION, button, count, element, icon, isQuestioned, isUnasked, ruleText, visible } from "./dom.js";

/** What went wrong, with its day and the tool that failed; nothing recorded is said, not guessed. */
function mistakeList(mistakes, format) {
  return element(
    "ul",
    { class: "mistakes" },
    mistakes.map(({ day, tool, text }) =>
      element(
        "li",
        {},
        (day || tool) && element("span", { class: "quiet" }, [day && format.day(day), tool].filter(Boolean).join(", ")),
        element("span", { dir: "auto" }, visible(text)),
      ),
    ),
  );
}

function empty(title, ...text) {
  return element("div", { class: "empty" }, element("h2", { tabindex: "-1", key: "heading" }, title), ...text);
}

function heading(text) {
  return element("h2", { class: "answer", tabindex: "-1", key: "heading" }, text);
}

function noRoom(rules, format, path) {
  const full = rules.used >= rules.room;
  return element(
    "div",
    { class: "notice warning", role: "note" },
    icon("alert-outline"),
    element(
      "p",
      {},
      element("strong", {}, full ? "There is no room for another rule. " : "Not every rule here fits. "),
      `The assistant reads ${format.number(rules.room)} characters of rules, and the ones in use fill `,
      `${format.number(rules.used)}. `,
      element("a", { href: `${path}/in-use` }, "Merge or remove rules in use"),
      full ? " first." : " first, or shorten the new one.",
    ),
  );
}

export function suggestedList(page) {
  const { rules, format, path } = page;
  const questioned = rules.in_use.filter(isQuestioned);
  const waiting = rules.suggested.length + questioned.length;
  const unasked = rules.in_use.filter(isUnasked).length;
  const lookThrough =
    unasked > 0 &&
    element(
      "p",
      {},
      unasked === 1 ? "One rule in use was never shown to you. " : `${unasked} rules in use were never shown to you. `,
      element("a", { href: `${path}/in-use` }, "Look through the rules in use"),
    );
  if (!waiting) {
    return [
      empty(
        "No new suggestions",
        element(
          "p",
          {},
          rules.learning
            ? "Every night the assistant looks at what went wrong. When it finds a rule worth having, it asks you here."
            : "Suggestions are switched off, so no new ones will appear.",
        ),
        lookThrough,
      ),
    ];
  }
  return [
    heading(`${count(waiting, "suggestion waits", "suggestions wait")} for your answer`),
    !rules.learning && element("p", { class: "quiet" }, "Suggestions are switched off, so no new ones will follow."),
    lookThrough,
    rules.suggested.some((rule) => !rule.fits) && noRoom(rules, format, path),
    questioned.map((rule) => questionedCard(rule, page)),
    rules.suggested.map((rule) => suggestedCard(rule, page)),
  ].flat();
}

function suggestedCard({ rule, mistakes, fits }, { rules, format, act, editRule }) {
  const couldFit = fits || rules.used < rules.room;
  const accept = () => act("accept", { rule }, "The rule is in use now");
  return element(
    "section",
    { class: "card", "aria-label": "New rule" },
    element("h3", {}, "New rule"),
    element("p", { class: "large" }, ruleText(rule)),
    mistakes.length > 0 && element("h4", {}, "The mistakes behind it"),
    mistakes.length > 0 && mistakeList(mistakes, format),
    element(
      "div",
      { class: "actions" },
      button("Accept", accept, { look: "strong", disabled: !fits, key: `accept ${rule}` }),
      button("Edit and accept", () => editRule({ rule, accept: true }), { disabled: !couldFit, key: `edit ${rule}` }),
      button("Reject", () => act("reject", { rule }, "Rejected. It will not be suggested again"), {
        key: `reject ${rule}`,
      }),
      !fits && element("span", { class: "quiet" }, "No room to accept it"),
    ),
  );
}

function questionedCard({ rule, questioned, read }, { act }) {
  return element(
    "section",
    { class: "card", "aria-label": "Rule in use that may be wrong" },
    element("h3", {}, "Remove this rule?"),
    element("p", { class: "large" }, ruleText(rule)),
    element("h4", {}, "Why it may be wrong"),
    element("p", { dir: "auto" }, questioned ? visible(questioned) : "No reason was given."),
    !read && element("p", { class: "quiet" }, "It is in the list, but does not reach the assistant: there is no room."),
    element(
      "div",
      { class: "actions" },
      button("Remove", () => act("remove", { rules: [rule] }, "Removed. You find it under Rejected"), {
        look: "strong",
        key: `remove ${rule}`,
      }),
      button("Keep", () => act("keep", { rules: [rule] }, "Kept. It will not be questioned again"), {
        key: `keep ${rule}`,
      }),
    ),
  );
}

export function inUseList(page) {
  const { rules, view, format } = page;
  if (!rules.in_use.length) {
    return [
      empty("No learned rules in use", element("p", {}, "A rule you accept appears here, and you can change it at any time.")),
    ];
  }
  const list = element("div", { class: "groups" });
  const showRules = () => {
    list.replaceChildren(...groups(page));
    page.showSelection();
  };
  const search = element("input", {
    type: "search",
    placeholder: "Search rules",
    "aria-label": "Search rules",
    value: view.search,
    key: "search",
    oninput: ({ target }) => {
      view.search = target.value;
      showRules();
    },
  });
  const filters = [
    ["unread", "Not read", rules.in_use.filter((rule) => !rule.read).length],
    ["unasked", "Never reviewed", rules.in_use.filter(isUnasked).length],
  ].filter(([, , number]) => number > 0);
  showRules();
  return [
    reach(rules, format),
    unaskedNote(rules),
    element(
      "div",
      { class: "tools" },
      element("label", { class: "search" }, icon("magnify"), search),
      filters.map(([name, label, number]) =>
        element(
          "button",
          {
            type: "button",
            class: "filter",
            "aria-pressed": String(view.filter === name),
            key: `filter ${name}`,
            onclick: () => {
              view.filter = view.filter === name ? undefined : name;
              page.render();
            },
          },
          `${label} (${number})`,
        ),
      ),
    ),
    list,
  ];
}

/** How many rules the assistant gets to see: the question this list answers first. */
function reach(rules, format) {
  const read = rules.in_use.filter((rule) => rule.read).length;
  const all = rules.in_use.length;
  const used = `${format.number(rules.used)} of ${format.number(rules.room)} characters used`;
  const full = Math.max(rules.used, rules.room);
  return element(
    "div",
    { class: "reach" },
    heading(read === all ? `The assistant reads ${count(all, "rule", "rules")}` : `The assistant reads only ${read} of ${all} rules`),
    element(
      "div",
      { class: "bar", role: "img", "aria-label": used },
      element("div", { class: "filled", style: `width:${(100 * Math.min(rules.used, rules.room)) / full}%` }),
      rules.used > rules.room && element("div", { class: "over" }),
    ),
    element(
      "p",
      { class: "quiet" },
      read === all
        ? `${used}.`
        : `It reads the first ${format.number(rules.room)} characters of this list, and the rules have ${format.number(rules.used)}. ` +
            "The grey ones do not fit and have no effect. Merge similar rules or remove some, and others move up.",
    ),
  );
}

function unaskedNote(rules) {
  const unasked = rules.in_use.filter(isUnasked).length;
  if (!unasked) return undefined;
  const which = unasked === rules.in_use.length ? "these rules" : `${unasked} of these rules`;
  return element(
    "div",
    { class: "notice", role: "note" },
    icon("information-outline"),
    element(
      "p",
      {},
      element("strong", {}, `You were never asked about ${which}. `),
      "An earlier version put them in use by itself, and they stay until you decide. Tick rules, then choose Keep or Remove.",
    ),
  );
}

function shownRules({ rules, view }) {
  const wanted = view.search.trim().toLocaleLowerCase();
  return rules.in_use.filter(
    (entry) =>
      (!wanted || entry.rule.toLocaleLowerCase().includes(wanted)) &&
      !(view.filter === "unread" && entry.read) &&
      !(view.filter === "unasked" && !isUnasked(entry)),
  );
}

function groups(page) {
  const shown = new Map(shownRules(page).map((entry) => [entry.rule, entry]));
  if (!shown.size) return [element("p", { class: "none" }, "No rule matches.")];
  const similar = page.rules.similar
    .map((group) => group.filter((rule) => shown.has(rule)).map((rule) => shown.get(rule)))
    .filter((group) => group.length > 1);
  const grouped = new Set(similar.flat().map(({ rule }) => rule));
  const others = [...shown.values()].filter(({ rule }) => !grouped.has(rule));
  return [
    similar.map((group) =>
      ruleGroup(`${group.length} similar rules`, group, page, (names) =>
        button("Merge", () => page.mergeRules(names), { look: "strong", key: `merge ${names[0]}` }),
      ),
    ),
    others.length > 0 && ruleGroup(similar.length ? "Other rules" : "Rules", others, page),
  ]
    .flat()
    .filter(Boolean);
}

function ruleGroup(title, entries, page, action) {
  const names = entries.map(({ rule }) => rule);
  const all = element("input", {
    type: "checkbox",
    "aria-label": `Select all: ${title}`,
    key: `all ${names[0]}`,
    onchange: ({ target }) => {
      names.forEach((rule) => (target.checked ? page.view.selected.add(rule) : page.view.selected.delete(rule)));
      page.showSelection();
    },
  });
  all.selects = names;
  return element(
    "section",
    { class: "card list", "aria-label": title },
    element("div", { class: "head" }, element("label", { class: "tick" }, all), element("h3", {}, title), action?.(names)),
    element("ul", { class: "rows" }, entries.map((entry) => ruleRow(entry, page))),
  );
}

function ruleRow(entry, page) {
  const { rule, read } = entry;
  const { view } = page;
  const row = element("li", { class: read ? "row" : "row unread" });
  const tick = element("input", {
    type: "checkbox",
    "aria-label": `Select: ${visible(rule)}`,
    key: `tick ${rule}`,
    onchange: ({ target }) => {
      if (target.checked) view.selected.add(rule);
      else view.selected.delete(rule);
      page.showSelection();
    },
  });
  tick.selects = [rule];
  const more = element(
    "button",
    {
      type: "button",
      class: "more",
      "aria-expanded": String(view.open.has(rule)),
      key: `open ${rule}`,
      onclick: () => {
        const open = !view.open.delete(rule);
        if (open) view.open.add(rule);
        more.setAttribute("aria-expanded", String(open));
        if (open) row.append(ruleDetails(entry, page));
        else row.querySelector(".details").remove();
      },
    },
    element(
      "span",
      {},
      ruleText(rule),
      element(
        "span",
        { class: "marks" },
        !read && element("span", {}, "Not read"),
        isUnasked(entry) && element("span", {}, "Never reviewed"),
        isQuestioned(entry) && element("span", { class: "alarm" }, "May be wrong"),
      ),
    ),
    icon("chevron-down"),
  );
  row.append(element("label", { class: "tick" }, tick), more);
  if (view.open.has(rule)) row.append(ruleDetails(entry, page));
  return row;
}

function ruleDetails(entry, { format, act, editRule, removeRules }) {
  const { rule, questioned, origin } = entry;
  return element(
    "div",
    { class: "details" },
    questioned && element("p", {}, element("strong", {}, "It may be wrong: "), visible(questioned)),
    origin.day && element("p", {}, `Added on ${format.day(origin.day)}.`),
    origin.mistakes.length > 0
      ? [element("h4", {}, "The mistakes behind it"), mistakeList(origin.mistakes, format)]
      : element("p", {}, "Why it was learned was not recorded."),
    element(
      "div",
      { class: "actions" },
      (isUnasked(entry) || isQuestioned(entry)) &&
        button("Keep", () => act("keep", { rules: [rule] }, "Kept"), { key: `keep ${rule}` }),
      button("Edit", () => editRule({ rule }), { key: `edit ${rule}` }),
      button("Remove", () => removeRules([rule]), { key: `remove ${rule}` }),
    ),
  );
}

export function rejectedList({ rules, format, path, act }) {
  if (!rules.rejected.length && !rules.kept.length) {
    return [
      empty(
        "Nothing rejected",
        element("p", {}, "Rules you reject or remove are listed here. They are not suggested again, and you can bring them back."),
      ),
    ];
  }
  const full = rules.rejected.some((rule) => !rule.fits);
  return [
    heading(rules.rejected.length ? `${count(rules.rejected.length, "rule", "rules")} you do not want` : "Nothing rejected"),
    element("p", { class: "quiet" }, "They have no effect and are not suggested again."),
    full && noRoom(rules, format, path),
    rules.rejected.length > 0 &&
      element(
        "section",
        { class: "card list" },
        element(
          "ul",
          { class: "rows" },
          rules.rejected.map(({ rule, origin, fits }) =>
            element(
              "li",
              { class: "row plain" },
              element(
                "div",
                {},
                ruleText(rule),
                origin.day && element("p", { class: "quiet" }, `Answered on ${format.day(origin.day)}`),
                origin.mistakes.length > 0 &&
                  element("details", {}, element("summary", {}, "The mistakes behind it"), mistakeList(origin.mistakes, format)),
              ),
              button("Bring back", () => act("restore", { rule }, "The rule is in use now"), {
                disabled: !fits,
                "aria-label": `Bring back: ${visible(rule)}`,
                key: `restore ${rule}`,
              }),
            ),
          ),
        ),
      ),
    rules.kept.length > 0 && [
      element("h2", { class: "second" }, "Kept"),
      element("p", { class: "quiet" }, "These rules looked wrong to the nightly check, and you kept them. They stay in use and are not questioned again."),
      element(
        "section",
        { class: "card list" },
        element("ul", { class: "rows" }, rules.kept.map((rule) => element("li", { class: "row plain" }, ruleText(rule)))),
      ),
    ],
  ].flat();
}

const PROBLEMS = {
  not_loaded: ["AI Suite is not running", "Home Assistant has not started it, or its language model server does not answer."],
  no_memory: [
    "Learned rules need Memory",
    "Rules are kept in the assistant's memory, which is not set up. Add Memory to AI Suite, then Self-improvement, which suggests the rules.",
  ],
  store_away: [
    "The memory folder cannot be reached",
    "Nothing is lost, and nothing can be changed right now. If the folder is on a network share, check that it is connected, then reload AI Suite.",
  ],
  unreadable: [
    "A file of the rules cannot be read",
    "Nothing was changed. It was probably edited by hand and is damaged. The Home Assistant log names the file.",
  ],
  lost: ["The rules could not be loaded", "Home Assistant did not answer. Check the connection and try again."],
};

export function problem(status, retry) {
  const [title, text] = PROBLEMS[status] ?? PROBLEMS.lost;
  return empty(
    title,
    element("p", {}, text),
    element("div", { class: "actions" }, button("Try again", retry, { look: "strong", key: "retry" }), element("a", { href: INTEGRATION }, "AI Suite integration")),
  );
}
