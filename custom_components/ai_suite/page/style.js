// Home Assistant's own variables carry every colour, size and distance, so themes and the dark mode apply here too.
export const STYLE = `
:host {
  display: block;
  min-height: 100%;
  --quiet: var(--secondary-text-color);
  --line: var(--divider-color);
  --tint: var(--ha-color-fill-primary-normal-resting, var(--secondary-background-color));
  --tint-hover: var(--ha-color-fill-primary-normal-hover, var(--divider-color));
  --on-tint: var(--ha-color-on-primary-normal, var(--primary-text-color));
  --hover: var(--ha-color-fill-neutral-quiet-hover, var(--secondary-background-color));
  --round: var(--ha-card-border-radius, 12px);
  color: var(--primary-text-color);
  background: var(--primary-background-color);
  font-family: var(--ha-font-family-body, Roboto, sans-serif);
  font-size: var(--ha-font-size-m, 14px);
  line-height: 1.6;
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
h1, h2, h3, h4, p, ul { margin: 0; padding: 0; }
h1, h2, h3, h4 { font-weight: var(--ha-font-weight-medium, 500); }
ul { list-style: none; }
a { color: var(--primary-color); }
p { max-width: 80ch; }
.quiet { color: var(--quiet); }
:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; border-radius: 4px; }
h2:focus { outline: none; }

header {
  position: sticky;
  top: 0;
  z-index: 2;
  display: flex;
  align-items: stretch;
  min-height: var(--header-height, 56px);
  padding: 0 12px;
  color: var(--sidebar-text-color, var(--primary-text-color));
  background: var(--sidebar-background-color, var(--card-background-color));
  border-bottom: 1px solid var(--line);
}
.title { display: flex; flex: 1; align-items: center; min-width: 0; }
ha-menu-button { color: var(--sidebar-icon-color); }
h1 { flex: 1; margin-inline-start: 12px; font-size: var(--ha-font-size-xl, 20px); font-weight: 400; line-height: 1.3; }
.integration { display: flex; gap: 8px; align-items: center; margin-inline-start: 16px; padding: 0 12px; color: inherit; text-decoration: none; }
.integration ha-icon { color: var(--sidebar-icon-color); }
nav { display: flex; }
nav a {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 0 16px;
  color: inherit;
  text-decoration: none;
  border-bottom: 2px solid transparent;
}
nav a:hover, .integration:hover { background: var(--hover); }
nav a[aria-current] { color: var(--primary-color); border-color: currentColor; }
.number { font-size: var(--ha-font-size-s, 12px); font-variant-numeric: tabular-nums; color: var(--quiet); }

main { display: flex; flex-direction: column; gap: 16px; max-width: 840px; margin: 0 auto; padding: 24px 16px 48px; }
.intro { color: var(--quiet); }
.answer { margin-top: 16px; font-size: var(--ha-font-size-2xl, 24px); font-weight: 400; line-height: 1.3; text-wrap: balance; }
.second { margin-top: 24px; font-size: var(--ha-font-size-l, 16px); }
.none { padding: 24px 0; color: var(--quiet); }
.empty { display: flex; flex-direction: column; gap: 8px; padding: 32px 0; }
.empty h2 { font-size: var(--ha-font-size-2xl, 24px); font-weight: 400; line-height: 1.3; }
.empty .actions { gap: 16px; margin-top: 8px; }

.card {
  background: var(--ha-card-background, var(--card-background-color));
  border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--line));
  border-radius: var(--round);
}
.card:not(.list) { display: flex; flex-direction: column; gap: 8px; padding: 16px; }
.card:not(.list) h3 { color: var(--quiet); font-size: var(--ha-font-size-m, 14px); }
.rule { overflow-wrap: anywhere; }
.large { font-size: var(--ha-font-size-l, 16px); }
h4 { margin-top: 8px; font-size: var(--ha-font-size-m, 14px); }
.mistakes { display: flex; flex-direction: column; gap: 8px; }
.mistakes li { overflow-wrap: anywhere; }
.mistakes .quiet { display: block; font-size: var(--ha-font-size-s, 12px); }
.actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 8px; }

.button, .filter {
  min-height: 40px;
  padding: 4px 16px;
  color: var(--on-tint);
  font: inherit;
  font-weight: var(--ha-font-weight-medium, 500);
  line-height: 1.3;
  background: none;
  border: 0;
  border-radius: 20px;
  cursor: pointer;
}
.button:hover { background: var(--hover); }
.button.strong { background: var(--tint); }
.button.strong:hover { background: var(--tint-hover); }
.button.round { width: 40px; padding: 0; color: var(--quiet); }
.button:focus-visible, .filter:focus-visible { border-radius: 20px; }
.button:disabled { color: var(--disabled-text-color); background: var(--hover); cursor: default; }

.notice { display: flex; gap: 12px; padding: 12px 16px; background: var(--ha-color-fill-neutral-quiet-resting, var(--secondary-background-color)); border-radius: var(--round); }
.notice ha-icon { flex: none; color: var(--quiet); }
.notice.warning { background: var(--ha-color-fill-warning-quiet-resting, var(--secondary-background-color)); }
.notice.warning ha-icon { color: var(--warning-color); }
.notice.failed { background: var(--ha-color-fill-danger-quiet-resting, var(--secondary-background-color)); }
.notice.failed ha-icon, .failure { color: var(--error-color); }

.reach { display: flex; flex-direction: column; gap: 12px; }
.bar { display: flex; gap: 2px; height: 8px; overflow: hidden; background: var(--line); border-radius: 4px; }
.filled { background: var(--primary-color); }
.over { flex: 1; background: var(--disabled-color, #bdbdbd); }

.tools { display: flex; flex-wrap: wrap; gap: 8px; }
.search { position: relative; flex: 1 1 240px; }
.search ha-icon { position: absolute; top: 8px; inset-inline-start: 12px; color: var(--quiet); pointer-events: none; }
.search input { width: 100%; height: 40px; padding: 0 12px 0 44px; }
input[type="search"], textarea {
  color: inherit;
  font: inherit;
  background: var(--card-background-color);
  border: 1px solid var(--ha-color-border-neutral-normal, var(--quiet));
  border-radius: 8px;
}
.filter { color: inherit; border: 1px solid var(--line); font-weight: 400; }
.filter:hover { background: var(--hover); }
.filter[aria-pressed="true"] { color: var(--on-tint); background: var(--tint); border-color: transparent; }

.groups { display: flex; flex-direction: column; gap: 16px; }
.head { display: flex; align-items: center; min-height: 56px; padding-inline-end: 12px; }
.head h3 { flex: 1; font-size: var(--ha-font-size-l, 16px); }
.tick { display: flex; flex: none; align-items: flex-start; justify-content: center; width: 48px; padding: 12px 0; cursor: pointer; }
.head .tick { align-items: center; }
input[type="checkbox"], input[type="radio"] { width: 20px; height: 20px; margin: 2px 0 0; accent-color: var(--primary-color); cursor: pointer; }
.row { display: flex; flex-wrap: wrap; border-top: 1px solid var(--line); }
.rows:first-child .row:first-child { border-top: 0; }
.more {
  display: flex;
  flex: 1;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  min-width: 0;
  padding: 12px 16px 12px 0;
  color: inherit;
  font: inherit;
  text-align: start;
  background: none;
  border: 0;
  cursor: pointer;
}
.more ha-icon { flex: none; color: var(--quiet); transition: transform 150ms ease-out; }
.more[aria-expanded="true"] ha-icon { transform: rotate(180deg); }
.more:hover ha-icon { color: var(--primary-color); }
.unread .more .rule { color: var(--quiet); }
.marks { display: flex; flex-wrap: wrap; gap: 0 16px; margin-top: 4px; color: var(--quiet); font-size: var(--ha-font-size-s, 12px); }
.marks:empty { display: none; }
.alarm { color: var(--ha-color-on-warning-normal, var(--primary-text-color)); }
.details { display: flex; flex-basis: 100%; flex-direction: column; gap: 8px; padding: 0 16px 16px 48px; }
.details .actions { margin-inline-start: -16px; }
.row.plain { flex-wrap: nowrap; gap: 16px; align-items: flex-start; justify-content: space-between; padding: 12px 8px 12px 16px; }
.row.plain .button { flex: none; }
summary { width: fit-content; cursor: pointer; }
summary + .mistakes { margin-top: 8px; }

.selection {
  position: absolute;
  top: calc(100% + 8px);
  inset-inline: 0;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
  width: fit-content;
  max-width: calc(100% - 32px);
  margin: 0 auto;
  padding: 8px;
  color: var(--primary-text-color);
  background: var(--card-background-color);
  border: 1px solid var(--line);
  border-radius: 28px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.3);
}
.selection span { margin-inline-end: 8px; font-variant-numeric: tabular-nums; }

dialog {
  width: min(640px, calc(100vw - 32px));
  max-height: calc(100dvh - 48px);
  padding: 0;
  overflow: hidden;
  color: inherit;
  background: var(--card-background-color);
  border: 0;
  border-radius: 24px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.4);
}
dialog[open] { display: flex; flex-direction: column; }
dialog::backdrop { background: rgba(0, 0, 0, 0.5); }
dialog h2 { padding: 24px 24px 8px; font-size: var(--ha-font-size-xl, 20px); line-height: 1.3; }
.body { display: flex; flex-direction: column; gap: 16px; padding: 0 24px 16px; overflow-y: auto; }
.foot { display: flex; flex-direction: column; gap: 8px; padding: 16px 24px; border-top: 1px solid var(--line); }
.foot .actions { justify-content: flex-end; }
.failure:empty { display: none; }
.choices { display: flex; flex-direction: column; }
.choices > * { display: flex; gap: 12px; align-items: flex-start; padding: 8px 0; border-top: 1px solid var(--line); }
.choices > :first-child { border-top: 0; }
.choice { cursor: pointer; }
.choice input { flex: none; }
.wording { display: flex; flex-direction: column; gap: 4px; }
.wording label { font-weight: var(--ha-font-weight-medium, 500); }
textarea { width: 100%; min-height: 96px; padding: 8px 12px; line-height: 1.6; resize: vertical; }

@media (max-width: 720px) {
  header { flex-wrap: wrap; padding: 0; }
  .title { min-height: var(--header-height, 56px); padding: 0 4px; }
  .integration { width: 56px; margin: 0; padding: 0; justify-content: center; }
  .integration span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  nav { order: 1; flex-basis: 100%; }
  nav a { flex: 1; justify-content: center; min-height: 48px; padding: 0 4px; }
  main { padding-top: 16px; }
  .details { padding-inline-start: 16px; }
  .row.plain { flex-direction: column; gap: 4px; }
  .row.plain .button { margin-inline-start: -16px; }
  .selection .button:not(.round) { padding-inline: 10px; }
  dialog { width: 100vw; max-width: 100vw; height: 100dvh; max-height: 100dvh; border-radius: 0; }
  .body { flex: 1; padding-inline: 16px; }
  dialog h2 { padding-inline: 16px; }
  .foot { padding-inline: 16px; }
}
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
`;
