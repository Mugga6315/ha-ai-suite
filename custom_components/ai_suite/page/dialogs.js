// The questions the page asks in a dialog: the wording of a rule, a merge, and whether rules really go.

import { button, count, element, ruleText } from "./dom.js";

/**
 * Asks in a modal dialog. `confirm` sends the answer and gives the text of what went wrong, or nothing: the dialog then
 * closes. What the user wrote stays while it is open. `complain` tells it on the page when the dialog was closed meanwhile.
 */
function ask(root, { title, body, footer = [], label, confirm, complain }) {
  const failure = element("p", { class: "failure", role: "alert" });
  const send = button(label, submit, { look: "strong" });
  const dialog = element(
    "dialog",
    { "aria-labelledby": "dialog-title", onclose: () => dialog.remove() },
    element("h2", { id: "dialog-title" }, title),
    element("div", { class: "body" }, body),
    element("div", { class: "foot" }, footer, failure, element("div", { class: "actions" }, button("Cancel", () => dialog.close()), send)),
  );
  async function submit() {
    send.disabled = true;
    failure.textContent = "";
    const wrong = await confirm();
    send.disabled = false;
    if (!wrong) dialog.close();
    else if (dialog.open) failure.textContent = wrong;
    else complain(wrong);
  }
  root.append(dialog);
  dialog.showModal();
  return dialog;
}

function wordingField(label, text, limit) {
  const field = element("textarea", { rows: "4", maxlength: String(limit), id: "wording", value: text });
  const length = element("span", { class: "quiet" });
  const showLength = () => (length.textContent = `${field.value.length} of ${limit} characters`);
  field.addEventListener("input", showLength);
  showLength();
  const write = (wording) => {
    field.value = wording;
    showLength();
  };
  return { field, write, block: element("div", { class: "wording" }, element("label", { for: "wording" }, label), field, length) };
}

export function askWording(root, { rule, accept, limit, confirm, complain }) {
  const { field, block } = wordingField("Rule", rule, limit);
  ask(root, {
    title: accept ? "Edit and accept" : "Edit rule",
    body: [element("p", {}, "Write it as one clear instruction. The assistant reads it before every request."), block],
    label: accept ? "Accept" : "Save",
    confirm: () => confirm(field.value),
    complain,
  });
  field.focus();
}

export function askMerge(root, { rules, limit, confirm, complain }) {
  const { field, write, block } = wordingField("The one rule that stays", rules[0], limit);
  const choices = rules.map((rule, index) =>
    element(
      "label",
      { class: "choice" },
      element("input", { type: "radio", name: "start", checked: index === 0, onchange: () => write(rule) }),
      ruleText(rule),
    ),
  );
  ask(root, {
    title: `Merge ${rules.length} rules into one`,
    body: [
      element("p", {}, "Choose the rule that says it best. You can change its words below. The others are removed for good."),
      element("div", { class: "choices", role: "radiogroup", "aria-label": "Rule to start from" }, choices),
    ],
    footer: [block],
    label: `Merge ${rules.length} rules`,
    confirm: () => confirm(field.value),
    complain,
  });
}

export function askRemoval(root, { rules, confirm, complain }) {
  ask(root, {
    title: `Remove ${count(rules.length, "rule", "rules")}?`,
    body: [
      element("p", {}, "The assistant no longer follows them, and they are not suggested again. You find them under Rejected, and can bring them back while there is room."),
      element("ul", { class: "choices" }, rules.map((rule) => element("li", {}, ruleText(rule)))),
    ],
    label: "Remove",
    confirm,
    complain,
  });
}
