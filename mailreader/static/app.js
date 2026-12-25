"use strict";

// Email content is untrusted, so everything here is placed on the page as plain
// text (textContent). Nothing from an email is ever treated as HTML or a link.
// The "Open in Gmail" address is built by the server from the email's ID.

const KEY = document.querySelector('meta[name="key"]').content;
const $ = (id) => document.getElementById(id);
const VIEWS = { all: "All", alerts: "Alerts", reply: "Reply needed", due: "Coming up" };
const CHECKS = { unsure: "Group is unsure", ai: "Sorted by AI" };
const STAGES = {
  connect: ["Connect", "Opens the mailbox read-only"],
  fetch: ["Fetch", "Gets only new mail"],
  clean: ["Clean", "Hides codes, removes clutter"],
  sort: ["Sort", "Picks a group and says why"],
  save: ["Save", "Keeps text on this computer"],
  summarise: ["Summarise", "AI on this computer"],
  alert: ["Alert", ""],
};
const state = { setup: null, page: "home", view: "all", group: "", q: "", offset: 0, open: null, jump: false, lastRun: null, accounts: [], aiDone: null };

// -- small helpers ------------------------------------------------------------
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name === "class") node.className = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name === "size") for (const [k, v] of Object.entries(value)) node.style[k] = v;
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}
const fill = (target, ...nodes) => target.replaceChildren(...nodes.flat().filter(Boolean));
const plural = (n, noun = "email") => `${n.toLocaleString()} ${noun}${n === 1 ? "" : "s"}`;

async function api(path, method = "GET", body) {
  let response;
  try {
    response = await fetch(`/api/${path}`, {
      method, headers: { "X-Key": KEY, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("The mail reader is stopped, so no alerts will come. Start it again and this page will reconnect.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : "That didn't work. Try again."), { status: response.status });
  return data;
}

let toastTimer;
function toast(text, action, run) {
  fill($("toast"), el("span", {}, text), action && el("button", { onclick: () => { $("toast").hidden = true; run(); } }, action));
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, action ? 9000 : 4500);
}
const guarded = (fn) => async (...args) => { try { return await fn(...args); } catch (e) { toast(e.message); } };

function confirmFirst(text, yes) {
  $("ask-text").textContent = text;
  $("ask-yes").textContent = yes;
  $("ask").showModal();
  return new Promise((resolve) => {
    const done = (answer) => () => { $("ask").close(); resolve(answer); };
    $("ask-yes").onclick = done(true);
    $("ask-no").onclick = done(false);
    $("ask").oncancel = () => resolve(false);
  });
}

const date = (seconds) => new Date(seconds * 1000);
const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const daysAhead = (d) => Math.round((midnight(d) - midnight(new Date())) / 86400000);
const clock = (d) => d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
const shortDay = (d) => d.toLocaleDateString([], { day: "numeric", month: "short" });
function ago(seconds) {
  const d = date(seconds), days = -daysAhead(d);
  return days <= 0 ? clock(d) : days === 1 ? "Yesterday" : shortDay(d);
}
function soon(d) {
  const days = daysAhead(d);
  return days === 0 ? "today" : days === 1 ? "tomorrow" : days < 0 ? "passed" : `in ${days} days`;
}

// -- pages --------------------------------------------------------------------
function go(page) {
  state.page = page;
  for (const section of document.querySelectorAll(".page")) section.hidden = section.id !== page;
  if (page !== "focus") { endSession(); session = null; }
  for (const button of document.querySelectorAll("nav button")) {
    if (button.dataset.page === (page === "focus" ? "home" : page)) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
  }
  return refresh();
}
function openMail(view, id = null) {
  Object.assign(state, { view, group: "", q: "", offset: 0, open: id, jump: Boolean(id) });
  $("search").value = "";
  return go("mail");
}
const refresh = guarded(async () => {
  if (state.page === "home") await showHome({ turn: true });
  if (state.page === "applications") await showApplications();
  if (state.page === "focus") await showFocus();
  if (state.page === "mail") await showMail();
  if (state.page === "settings") await showSettings();
});

// -- home: the whole inbox in one sentence, then in lines, then in full --------
const MINUTES = [2, 5, 10, 20];
const SHOWN = 10;        // lines and dates before "Show all"
const home = { data: null, show: "need", all: false, dates: false, open: null };
const ids = (mails) => mails.flatMap((m) => [m.id, ...m.also.map((c) => c.id)]);
const sum = (mails) => mails.reduce((total, m) => total + m.seconds, 0);
function lasts(seconds) {
  if (seconds < 60) return `${seconds} sec`;
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ""}`;
}
const colour = (group) => `c-${group}`;

// Every email that needs you belongs to exactly one phrase, so the numbers in the sentence add up.
const PHRASES = {
  answer: { colour: "job", title: "Answers to your applications", say: (n) => `${n} answer${n === 1 ? "" : "s"} to your applications`, is: (m) => m.alerts.some((a) => /^(Accepted|Next round|Reply|Rejected)\b/.test(a)) },
  test: { colour: "test", title: "Tests", say: (n) => `${n} test${n === 1 ? "" : "s"}`, is: (m) => m.grp === "test" },
  reply: { colour: "needs_reply", title: "Questions to answer", say: (n) => `${n} question${n === 1 ? "" : "s"} to answer`, is: (m) => m.wants_reply },
  bill: { colour: "bill", title: "Bills to pay", say: (n) => `${n} bill${n === 1 ? "" : "s"} to pay`, is: (m) => m.grp === "bill" && m.due },
  date: { colour: "meeting", title: "Meetings and other dates", say: (n) => `${n} date${n === 1 ? "" : "s"} to keep`, is: (m) => m.due && daysAhead(date(m.due)) >= 0 },
  alert: { colour: "job", title: "Matches for your alerts", say: (n) => `${n} alert${n === 1 ? "" : "s"}`, is: () => true },
};
const phraseOf = (m) => Object.keys(PHRASES).find((key) => PHRASES[key].is(m));
function chosen(show = home.show) {
  const mails = home.data.mails;
  if (show === "need") return mails.filter((m) => m.score);
  if (show === "rest") return mails.filter((m) => !m.score);
  if (PHRASES[show.slice(1)] && show[0] === "~") return mails.filter((m) => m.score && phraseOf(m) === show.slice(1));
  return mails.filter((m) => m.grp === show);
}

async function showHome({ quiet = false, turn = false } = {}) {
  const [data, settings] = await Promise.all([api(`home?account=${$("account").value}`), api("settings")]);
  home.data = data;
  countAlerts(data.alerts);
  if (!chosen().length) home.show = chosen("need").length ? "need" : Object.keys(state.setup.groups).find((g) => chosen(g).length) || "need";
  drawSentence();
  drawRing(turn);
  drawDates();
  drawCategories();
  if (!quiet || !home.open) drawLines();  // a background update must not disturb the email being read
  drawWords("ids", settings.ids);
  drawWords("keywords", settings.keywords);
  $("forms-note").textContent = { forms: "Emails with a form count too.", files: "Emails with a form or any attached file count too.", off: "" }[settings.files]
    + (settings.notify ? "" : " Windows notifications are switched off in Settings.");
}

function pick(show) {
  Object.assign(home, { show, all: false, open: null });
  drawCategories();
  drawLines();
  if (matchMedia("(max-width: 900px)").matches || $("cat-name").getBoundingClientRect().top > innerHeight - 120) $("cat-name").scrollIntoView({ block: "center" });
}

// "a, b and c." with each comma and the full stop kept on the same line as the phrase before it.
const listOut = (parts) => parts.flatMap((part, i) => {
  const left = parts.length - 1 - i;
  return left === 1 ? [part, " and "] : [el("span", { class: "keep" }, part, left ? "," : "."), left ? " " : ""];
});

function drawSentence() {
  const { mails, recent, days } = home.data, need = chosen("need"), rest = mails.length - need.length;
  const phrase = (show, tone, text) => el("button", { class: `phrase ${colour(tone)}`, onclick: () => pick(show) }, text);
  const parts = Object.entries(PHRASES).map(([key, p]) => [p, `~${key}`, chosen(`~${key}`).length]).filter(([, , n]) => n).map(([p, show, n]) => phrase(show, p.colour, p.say(n)));
  const others = rest ? phrase("rest", "other", plural(rest)) : null;
  fill($("sentence"), ...(!recent && !mails.length ? ["No recent mail yet."]
    : !mails.length ? [`You're all caught up on the last ${days} days.`]
    : !need.length ? ["Nothing needs you. ", others, " can wait."]
    : ["You have ", ...listOut(parts), ...(rest ? [" The other ", others, " can wait."] : [])]));
  $("time").hidden = !need.length;
  fill($("minutes"), MINUTES.map((n) => el("button", { onclick: guarded(async () => {
    const { plan, mails: fresh } = await api(`home?account=${$("account").value}&minutes=${n}`);
    startSession(fresh.filter((m) => plan.includes(m.id)), n * 60);
  }) }, `${n} min`)));
}

function drawRing(turn) {
  const groups = state.setup.groups, need = chosen("need").length;
  const parts = Object.keys(groups).map((g) => ({ group: g, size: chosen(g).length })).filter((p) => p.size)
    .map((p) => ({ ...p, tone: colour(p.group), label: `${groups[p.group]}: ${plural(p.size)}` }));
  $("ring").parentElement.hidden = !parts.length;
  $("ring-number").textContent = need;
  $("ring-label").textContent = `of ${home.data.mails.length} need${need === 1 ? "s" : ""} you`;
  $("ring").setAttribute("aria-label", parts.map((p) => p.label).join(", "));
  drawDial($("ring"), parts, home.data.mails.length, { turn, onpick: (p) => pick(p.group) });
}

function until(m) {
  const d = date(m.due), minutes = Math.round((d - Date.now()) / 60000);
  if (m.due_has_time && minutes < 0) return "started";
  if (m.due_has_time && minutes < 24 * 60) return minutes < 60 ? `in ${minutes} min` : `in ${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  return soon(d);
}
function drawDates() {
  const dates = home.data.dates, shown = home.dates ? dates : dates.slice(0, 4);
  fill($("dates"), shown.map((m) => el("li", {}, el("button", { class: `date ${colour(m.grp)}`, onclick: () => openMail("all", m.id) },
    el("span", { class: "leaf" }, el("span", {}, date(m.due).toLocaleDateString([], { month: "short" })), el("b", {}, date(m.due).getDate()), el("span", {}, date(m.due).toLocaleDateString([], { weekday: "short" }))),
    el("span", { class: "about" }, el("b", {}, until(m).replace(/^./, (c) => c.toUpperCase()), m.due_has_time ? `, ${clock(date(m.due))}` : ""),
      el("span", { class: "sub" }, m.subject),
      el("span", { class: "muted" }, `${m.grp === "test" ? "Test" : m.due_kind === "due" ? "Deadline" : state.setup.groups[m.grp]}, ${m.from_name}`),
      m.alerts.filter((a) => a.startsWith("Your ID:")).map((a) => el("span", { class: "tag alert" }, a)))))));
  $("no-dates").hidden = dates.length > 0;
  $("no-dates").textContent = "No tests or other dates found for the next 60 days. When an email brings one, it shows up here and you get a notification.";
  $("dates-more").hidden = dates.length <= 4;
  $("dates-more").textContent = home.dates ? "Show fewer" : `Show ${dates.length - 4} more`;
}

function mostly(mails) {
  const count = {};
  for (const m of mails) count[m.from_name] = (count[m.from_name] || 0) + 1;
  const names = Object.entries(count).sort((a, b) => b[1] - a[1]).map(([name]) => name);
  return `${names.slice(0, 2).join(", ")}${names.length > 2 ? ` and ${names.length - 2} more` : ""}`;
}
function drawCategories() {
  const on = home.show[0] === "~" ? "need" : home.show;
  const item = (show, name, tone) => {
    const mails = chosen(show);
    return mails.length > 0 && el("button", { "aria-pressed": String(on === show), onclick: () => pick(show) },
      el("i", { class: `dot ${tone}` }), el("span", { class: "words-of" }, el("span", { class: "title" }, name), el("span", { class: "sub muted" }, mostly(mails))), el("span", { class: "count" }, mails.length));
  };
  fill($("cats"), item("need", "Needs you", "c-need"), Object.entries(state.setup.groups).map(([key, name]) => item(key, name, colour(key))));
}

function drawLines() {
  const mails = chosen(), shown = home.all ? mails : mails.slice(0, SHOWN), phrase = home.show[0] === "~" && PHRASES[home.show.slice(1)];
  $("cat-name").textContent = home.show === "need" ? "Needs you" : home.show === "rest" ? "Can wait" : phrase ? phrase.title : state.setup.groups[home.show];
  $("cat-line").textContent = mails.length ? `${plural(mails.length)}, ${lasts(sum(mails))} to read in full` : "";
  fill($("lines"), mails.length ? shown.map(lineRow) : el("li", { class: "empty" }, "Nothing here."));
  $("lines-more").hidden = mails.length <= SHOWN;
  $("lines-more").textContent = home.all ? "Show fewer" : `Show all ${mails.length}`;
  // Clearing never takes emails that need you, or that the sorting wasn't sure about.
  const clearable = mails.filter((m) => !m.score && (m.sure || m.grp === "newsletter"));
  $("cat-clear").hidden = !clearable.length;
  $("cat-clear").textContent = `Clear ${clearable.length === mails.length ? "all" : "the"} ${clearable.length}${clearable.length === mails.length ? "" : " that can wait"}`;
  $("cat-clear").onclick = () => clear(clearable, `Cleared ${plural(clearable.length)}.`);
}

function badges(m) {
  const list = [], due = m.due && date(m.due);
  if (m.alerts.some((a) => a.startsWith("Your ID:"))) list.push(["alert", "Your ID"]);
  if (due && daysAhead(due) >= 0 && m.grp !== "newsletter") list.push(["due", `${shortDay(due)}${m.due_has_time ? `, ${clock(due)}` : ""}`]);
  if (m.wants_reply) list.push(["ask", "Reply"]);
  for (const a of m.alerts) if (a !== "Test" && !a.startsWith("Your ID:")) list.push(["alert", a.split(":")[0]]);
  if (!m.sure && m.grp !== "newsletter") list.push(["", "Not sure"]);
  return el("span", { class: "badges" }, list.slice(0, 2).map(([kind, text]) => el("span", { class: `tag ${kind}` }, text)));
}
function lineRow(m) {
  const open = home.open === m.id;
  const row = el("li", { class: open ? "open" : "", "data-id": m.id }, el("button", { class: "line-of", "aria-expanded": String(open), onclick: guarded(() => unfold(m, row)) },
    el("i", { class: `slab ${colour(m.grp)}` }), el("b", { class: "from" }, m.from_name), el("span", { class: "gist-of" }, m.line), badges(m), el("span", { class: "time" }, ago(m.sent)),
    el("span", { class: "more-of" }, open ? "Less" : "More")));
  return row;
}
async function unfold(m, row) {
  const again = home.open === m.id, before = home.open;
  home.open = again ? null : m.id;
  if (before) { const old = $("lines").querySelector(`[data-id="${before}"]`), mail = home.data.mails.find((x) => x.id === before); if (old && mail) old.replaceWith(row = lineRow(mail)); }
  if (again) return row.querySelector("button").focus();
  const full = await api(`messages/${m.id}`), fresh = lineRow(m);
  if (home.open !== m.id) return;
  fresh.append(el("div", { class: "unfolded" }, inFull(m, full),
    el("div", { class: "decide" }, el("button", { class: "primary", onclick: () => { home.open = null; clear([m], "Done."); } }, "Done"),
      full.web && el("a", { class: "button", href: full.web, target: "_blank", rel: "noopener noreferrer" }, m.wants_reply ? "Reply in Gmail" : "Open in Gmail"),
      el("button", { class: "link", onclick: () => openMail("all", m.id) }, "Change category or block sender"))));
  $("lines").querySelector(`[data-id="${m.id}"]`)?.replaceWith(fresh);
  fresh.querySelector("button").focus();
}

// The third step: summary, date, where it says so, and the whole email.
function inFull(m, full) {
  const due = m.due && date(m.due), boxes = state.accounts.length > 1 ? [m, ...m.also].map((c) => mailbox(c)).join(" and ") : "";
  return [
    el("p", { class: "who" }, el("i", { class: `dot ${colour(m.grp)}` }), el("b", {}, m.from_name), ` ${ago(m.sent)}${boxes ? `, to ${boxes}` : ""}`),
    el("h3", { tabindex: -1 }, m.subject),
    m.by_ai && el("p", { class: "gist" }, m.line),
    tags(m, "focus"),
    due && daysAhead(due) >= 0 && el("div", { class: "note" }, el("h4", {}, `${m.due_kind === "due" ? "Due" : "Happens"} ${due.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}${m.due_has_time ? `, ${clock(due)}` : ""} (${until(m)})`), el("blockquote", {}, m.due_quote)),
    m.attachments.length > 0 && el("p", { class: "muted" }, `Attached, not downloaded: ${m.attachments.slice(0, 5).join(", ")}.`),
    el("details", { class: "whole", open: !m.by_ai }, el("summary", {}, `Read the whole email (${lasts(m.seconds)})`), el("div", { class: "body" }, full.text || "This email has no text.")),
  ];
}

// -- applications -------------------------------------------------------------
// How the sentence at the top counts them. The order is also the order on the page.
const RESULTS = {
  accepted: (n) => `${n} accepted you`,
  next: (n) => `${n} invited you to the next round`,
  reply: (n) => `${n} replied`,
  rejected: (n) => `${n} rejected you`,
  applied: (n) => `${n} ${n === 1 ? "hasn't" : "haven't"} answered yet`,
};
const apps = { all: [], show: "", open: null };

async function showApplications(quiet = false) {
  const data = await api("applications"), account = Number($("account").value);
  // With one mailbox chosen, applications added by hand or from sent mail stay visible.
  apps.all = data.applications.filter((a) => !account || !a.events.some((e) => e.account_id) || a.events.some((e) => e.account_id === account));
  if (apps.show && !apps.all.some((a) => a.status === apps.show)) apps.show = "";
  $("sent").checked = data.sent;
  $("app-date").max = localDay(new Date());
  $("app-date").value ||= localDay(new Date());
  $("apps-note").textContent = data.waiting ? `The AI is still reading ${plural(data.waiting)}, so more may be added.` : "";
  const parts = Object.entries(RESULTS).map(([key, say]) => [key, say, apps.all.filter((a) => a.status === key).length]).filter(([, , n]) => n)
    .map(([key, say, n]) => el("button", { class: `phrase r-${key}`, onclick: () => { apps.show = key; drawApplications(); } }, say(n)));
  fill($("apps-sentence"), ...(apps.all.length ? [`You have ${plural(apps.all.length, "application")}: `, ...listOut(parts)]
    : ["No applications found yet."]));
  if (!quiet || !apps.open) drawApplications();  // a background update must not close what you are reading
}
const localDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

function drawApplications() {
  const shown = apps.all.filter((a) => !apps.show || a.status === apps.show);
  $("apps-name").textContent = apps.show ? state.setup.results[apps.show] : "All applications";
  $("apps-all").hidden = !apps.show;
  fill($("apps-list"), shown.length ? shown.map(applicationRow) : el("li", { class: "empty" }, "They appear here by themselves when a confirmation or an answer arrives."));
}

function applicationRow(a) {
  const open = apps.open === a.id, last = a.events[0];
  return el("li", { class: open ? "open" : "", "data-id": a.id }, el("button", { class: "line-of", "aria-expanded": String(open), onclick: () => { apps.open = open ? null : a.id; drawApplications(); $("apps-list").querySelector(`[data-id="${a.id}"] button`)?.focus(); } },
    el("i", { class: `slab r-${a.status}` }), el("b", { class: "from" }, a.company), el("span", { class: "gist-of" }, a.role || last?.quote || last?.subject || ""),
    el("span", { class: "badges" }, el("span", { class: `tag s-${a.status}` }, state.setup.results[a.status])), el("span", { class: "time" }, ago(a.updated)), el("span", { class: "more-of" }, open ? "Less" : "More")),
    open && inDetail(a));
}

function inDetail(a) {
  const change = (body, text) => guarded(async () => { await api(`applications/${a.id}`, "POST", body()); await showApplications(); if (text) toast(text); });
  const how = { ai: "Matched by AI. ", you: "You changed this. ", sent: "From your sent mail. ", added: "You added this. " };
  const status = el("select", { onchange: () => change(() => ({ status: status.value }))() }, Object.entries(state.setup.results).map(([k, name]) => el("option", { value: k, selected: k === a.status }, name)));
  const company = el("input", { value: a.company, maxlength: 80, required: true }), role = el("input", { value: a.role, maxlength: 80 });
  const others = apps.all.filter((o) => o.id !== a.id);
  const same = el("select", { onchange: guarded(async () => {
    const other = others.find((o) => o.id === Number(same.value));
    if (!other || !await confirmFirst(`Join "${a.company}" with "${other.company}${other.role ? `, ${other.role}` : ""}"? They become one application.`, "Join")) { same.value = ""; return; }
    await api(`applications/${a.id}/merge/${other.id}`, "POST");
    apps.open = other.id;
    await showApplications();
  }) }, el("option", { value: "" }, "Choose"), others.map((o) => el("option", { value: o.id }, `${o.company}${o.role ? `, ${o.role}` : ""}`)));
  return el("div", { class: "unfolded" },
    el("h3", {}, a.role ? `${a.role} at ${a.company}` : a.company),
    el("ol", { class: "story" }, a.events.map((e) => el("li", { class: `r-${e.stage}` },
      el("b", {}, state.setup.results[e.stage]), el("span", { class: "muted" }, ` ${date(e.at).toLocaleDateString([], { day: "numeric", month: "long", year: "numeric" })}`),
      e.quote && el("blockquote", {}, e.quote),
      el("div", { class: "muted" }, how[e.by] || "", e.message_id ? `${e.from_name}: ${e.subject}` : e.by === "rules" || e.by === "ai" ? "The email itself isn't stored any more." : ""),
      e.message_id && el("div", { class: "row" }, el("button", { class: "link", onclick: () => openMail("all", e.message_id) }, "Open the email"),
        el("button", { class: "link", onclick: guarded(async () => { await api(`messages/${e.message_id}/detach`, "POST"); await showApplications(); toast("Taken out of this application."); }) }, "Not about this application"))))),
    el("details", { class: "more" }, el("summary", {}, "Something wrong? Correct it"),
      el("form", { class: "fix", onsubmit: (event) => { event.preventDefault(); change(() => ({ company: company.value, role: role.value }), "Saved.")(); } },
        el("div", { class: "fields" }, el("label", {}, "Company or college", company), el("label", {}, "Job or course", role), el("label", {}, "Status", status), others.length > 0 && el("label", {}, "The same as", same)),
        el("div", { class: "decide" }, el("button", { class: "primary" }, "Save"), el("button", { type: "button", class: "danger", onclick: guarded(async () => {
          await api(`applications/${a.id}`, "POST", { hidden: true });
          apps.open = null;
          await showApplications();
          toast("Removed from the list.", "Undo", guarded(async () => { await api(`applications/${a.id}`, "POST", { hidden: false }); await showApplications(); }));
        }) }, "Remove from the list")))));
}

// "Clear" and "Done" only change this page. The mailbox itself is never touched.
const mark = (mails, reviewed) => api("review", "POST", { ids: ids(mails), reviewed });
const clear = guarded(async (mails, text) => {
  await mark(mails, true);
  await showHome();
  toast(text, "Undo", guarded(async () => { await mark(mails, false); await showHome(); }));
});

// -- the ring -----------------------------------------------------------------
function shape(tag, props = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(props)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}
const RING = 122, WIDE = 30, GAP = 1.3;  // sizes in the 320 by 320 drawing; the gap is in degrees
const at = (angle, r) => [160 + r * Math.sin(angle * Math.PI / 180), 160 - r * Math.cos(angle * Math.PI / 180)].map((n) => n.toFixed(2)).join(" ");
const arc = (from, to) => `M ${at(from, RING)} A ${RING} ${RING} 0 ${to - from > 180 ? 1 : 0} 1 ${at(to, RING)}`;

let turning;
function drawDial(target, items, whole, { turn = false, onpick, now = -1, hand = null } = {}) {
  cancelAnimationFrame(turning);
  whole = Math.max(whole, items.reduce((total, x) => total + x.size, 0));
  const draw = (limit) => {
    const parts = [shape("circle", { cx: 160, cy: 160, r: RING, class: "ring", "stroke-width": WIDE })];
    let used = 0;
    items.forEach((x, i) => {
      const from = 360 * used / whole + GAP / 2, to = Math.min(Math.max(360 * (used + x.size) / whole - GAP / 2, from + 0.8), limit, 359.9);
      used += x.size;
      if (to <= from) return;
      const slice = shape("path", { d: arc(from, to), class: `slice ${x.tone}${now >= 0 && i < now ? " past" : ""}${now >= 0 && i > now ? " next" : ""}`, "stroke-width": WIDE });
      if (x.label) slice.append(shape("title", {}, x.label));
      if (onpick) slice.addEventListener("click", () => onpick(x));
      parts.push(slice);
    });
    if (hand !== null) parts.push(shape("path", { d: `M ${at(360 * hand, RING - WIDE / 2 - 8)} L ${at(360 * hand, RING + WIDE / 2 + 8)}`, class: "hand" }));
    target.replaceChildren(...parts);
  };
  if (!turn || matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) return draw(360);
  const began = performance.now();
  const frame = (t) => {
    const part = Math.min((t - began) / 600, 1);
    draw(360 * (1 - (1 - part) ** 3));
    if (part < 1) turning = requestAnimationFrame(frame);
  };
  turning = requestAnimationFrame(frame);
}

// -- one email at a time ------------------------------------------------------
let session = null;
function startSession(mails, seconds) {
  if (!mails.length) return;
  session = { mails, at: 0, budget: seconds, ends: Date.now() + seconds * 1000, began: Date.now(), done: [], kept: session?.kept || [] };
  session.timer = setInterval(tick, 1000);
  go("focus");
}
function endSession() {
  if (!session) return;
  clearInterval(session.timer);
  window.speechSynthesis?.cancel();
}
const slices = () => session.mails.map((m) => ({ size: m.seconds, tone: colour(m.grp) }));
const left = () => Math.round((session.ends - Date.now()) / 1000);

function tick() {
  if (state.page !== "focus") return endSession();
  const s = left();
  $("focus-time").textContent = s > 0 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} left` : "Time's up";
  drawDial($("focus-dial"), slices(), session.budget, { now: session.at, hand: Math.min(1, 1 - s / session.budget) });
}

async function showFocus() {
  const m = session.mails[session.at];
  if (!m) return finish();
  tick();
  $("focus-place").textContent = `Email ${session.at + 1} of ${session.mails.length}`;
  const full = await api(`messages/${m.id}`);
  if (session?.mails[session.at] !== m) return;  // stopped in the meantime
  fill($("focus-card"), inFull(m, full));
  fill($("focus-actions"),
    el("button", { onclick: () => next(false) }, "Keep for later", el("kbd", {}, "L")),
    full.web && el("a", { class: "button", href: full.web, target: "_blank", rel: "noopener noreferrer" }, m.wants_reply ? "Reply in Gmail" : "Open in Gmail"),
    el("button", { class: "primary", onclick: () => next(true) }, "Done, next", el("kbd", {}, "D")));
  $("focus-actions").hidden = false;
  const voice = localVoice();
  $("listen").hidden = !voice;
  $("stop").hidden = false;
  $("focus-card").querySelector("h3").focus({ preventScroll: true });
  window.scrollTo(0, 0);
  say(m);
}

const next = guarded(async (done) => {
  const m = session.mails[session.at];
  if (!m || session.busy) return;
  session.busy = true;
  try {
    if (done) { await mark([m], true); session.done.push(m); } else session.kept.push(m.id);
    session.at += 1;
    await showFocus();
  } finally { session.busy = false; }
});

async function finish() {
  endSession();
  const took = Math.round((Date.now() - session.began) / 1000), spare = left(), { done, kept } = session;
  const data = await api(`home?account=${$("account").value}`);
  if (state.page !== "focus") return;
  const waiting = data.mails.filter((m) => m.score && !kept.includes(m.id)), rest = data.mails.filter((m) => !m.score);
  const budget = spare >= 30 ? spare : Math.max(session.budget, 60), more = [];
  for (const m of waiting) if (sum(more) + m.seconds <= budget || !more.length) more.push(m);
  countAlerts(data.alerts);
  drawDial($("focus-dial"), slices(), session.budget, { now: session.mails.length });
  $("focus-time").textContent = "Finished";
  $("focus-place").textContent = "";
  $("listen").hidden = $("stop").hidden = true;
  fill($("focus-card"), el("h3", { tabindex: -1 }, waiting.length ? "Good stopping point" : kept.length ? "You've seen everything that needs you" : "You're all caught up"),
    el("p", { class: "gist" }, `${done.length ? `${plural(done.length)} done` : "Nothing marked as done"} in ${lasts(Math.max(took, 1))}.${kept.length ? ` ${kept.length} kept for later.` : ""}`),
    rest.length > 0 && el("p", { class: "muted" }, `${plural(rest.length, "other email")} can wait. Reading ${rest.length === 1 ? "it" : "them all"} would take about ${lasts(sum(rest))}.`));
  fill($("focus-actions"), el("button", { class: more.length ? "" : "primary", onclick: () => { session = null; go("home"); } }, "Back to Home"),
    more.length > 0 && el("button", { class: "primary", onclick: () => startSession(more, Math.max(budget, 60)) }, `Keep going: ${more.length} more, ${lasts(sum(more))}`));
  $("focus-card").querySelector("h3").focus({ preventScroll: true });
}

// Reads aloud only with a voice installed on this computer. Online voices would send the text away.
const localVoice = () => window.speechSynthesis?.getVoices().filter((v) => v.localService && v.lang.startsWith("en"))[0];
let aloud = false;
function say(m) {
  window.speechSynthesis?.cancel();
  const voice = localVoice();
  if (!aloud || !voice) return;
  const words = new SpeechSynthesisUtterance(`${m.from_name}. ${m.subject}. ${m.line}`);
  words.voice = voice;
  window.speechSynthesis.speak(words);
}

function drawWords(kind, words) {
  fill($(kind), words.map((word) => el("span", {}, word, el("button", { type: "button", "aria-label": `Remove ${word}`, onclick: guarded(async () => {
    await api(`${kind}/remove`, "POST", kind === "ids" ? { id: word } : { word });
    await showHome();
  }) }, "×"))));
}

function countAlerts(count) {
  document.title = count ? `(${count}) Mail reader` : "Mail reader";
}

async function showNotifyProblem() {
  const { problem } = (await api("settings")).notify ? await api("notify-problem") : { problem: "" };
  $("notify-problem").hidden = !problem;
  $("notify-problem").firstElementChild.textContent = problem;
}

// -- mail ---------------------------------------------------------------------
const mailbox = (m) => state.accounts.length > 1 ? state.accounts.find((a) => a.id === m.account_id)?.email : "";

async function showMail(append = false, quiet = false) {
  fill($("views"), Object.entries(VIEWS).map(([key, name]) => el("button", {
    "aria-pressed": String(key === state.view), onclick: () => { Object.assign(state, { view: key, offset: 0, open: null }); refresh(); } }, name)));
  $("group").value = CHECKS[state.view] ? `view:${state.view}` : state.group;
  const query = `messages?days=90&account=${$("account").value}&view=${state.view}&group=${state.group}&q=${encodeURIComponent(state.q)}&offset=${state.offset}`;
  const data = await api(query);
  const items = data.messages.map((m) => el("li", {}, el("button", { class: m.unread ? "unread" : "", "data-id": m.id, onclick: () => read(m.id, true) },
    el("div", { class: "line" }, el("span", { class: "from" }, m.from_name), el("span", { class: "time" }, state.view === "due" ? `${shortDay(date(m.due))}, ${soon(date(m.due))}` : ago(m.sent))),
    el("div", { class: "subject" }, m.subject), el("div", { class: "preview" }, m.ai_verified ? m.ai_summary : m.preview), tags(m, "mail"))));
  if (append) $("list").append(...items); else fill($("list"), items);
  const shown = $("list").children.length;
  $("list-count").textContent = data.total ? `${plural(data.total)}${state.view === "due" ? ", soonest first" : ""}` : "";
  $("more").hidden = shown >= data.total;
  if (!data.total) {
    fill($("reader"), el("p", { class: "empty" }, state.q ? "No email matches that search." : "Nothing here."));
    return;
  }
  if (append) return;
  if (quiet && state.open) {  // a background update must not disturb the email being read
    $("list").querySelector(`[data-id="${state.open}"]`)?.setAttribute("aria-current", "true");
    return;
  }
  const wanted = state.open && data.messages.some((m) => m.id === state.open) ? state.open : data.messages[0].id;
  const jump = state.jump;
  state.jump = false;
  await read(state.open || wanted, jump);
}

const tags = (m, where) => el("div", { class: "tags" },
  m.alerts.filter((a) => a !== "Test" || where !== "mail").map((a) => el("span", { class: "tag alert" }, a)),
  where !== "focus" && m.due && daysAhead(date(m.due)) >= 0 ? el("span", { class: "tag due" }, `${m.due_kind === "due" ? "Due" : "On"} ${shortDay(date(m.due))}, ${m.due_has_time ? clock(date(m.due)) : soon(date(m.due))}`) : null,
  m.wants_reply && !m.reviewed ? el("span", { class: "tag ask" }, "Reply needed") : null,
  where === "mail" && !(m.grp === "needs_reply" && m.wants_reply && !m.reviewed) ? el("span", { class: "tag" }, state.setup.groups[m.grp]) : null,
  where === "mail" && m.reviewed ? el("span", { class: "tag" }, "✓ Done") : null,
  where === "mail" && mailbox(m) ? el("span", { class: "tag" }, mailbox(m)) : null);

const read = guarded(async (id, chosen) => {
  const m = await api(`messages/${id}`);
  state.open = id;
  for (const b of $("list").querySelectorAll("button")) {
    if (Number(b.dataset.id) === id) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current");
  }
  drawReader(m);
  $("reader").scrollTop = 0;
  if (chosen && matchMedia("(max-width: 900px)").matches) $("reader").scrollIntoView({ block: "start" });
});

let moreOpen = false;  // stays as you left it from one email to the next
function drawReader(m) {
  const groups = state.setup.groups, due = m.due && date(m.due);
  const pick = el("select", { onchange: () => correct(m, pick.value) }, Object.entries(groups).map(([k, name]) => el("option", { value: k, selected: k === m.grp }, name)));
  const names = m.attachments.slice(0, 5).join(", ") + (m.attachments.length > 5 ? ` and ${m.attachments.length - 5} more` : "");
  const extra = [m.codes_hidden ? `${plural(m.codes_hidden, "code")} hidden` : "", m.attachments.length ? `Attached, not downloaded: ${names}` : ""].filter(Boolean).join(". ");
  fill($("reader"),
    el("h2", {}, m.subject),
    el("p", { class: "muted meta" }, `${m.from_name}${m.from_addr && m.from_addr !== m.from_name ? ` (${m.from_addr})` : ""}, ${date(m.sent).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}`),
    el("div", { class: "decide" },
      m.reviewed ? el("button", { onclick: () => review(m, null, false) }, "Mark as not done") : el("button", { class: "primary", onclick: () => review(m, null, true) }, "Done"),
      m.web && el("a", { class: "button", href: m.web, target: "_blank", rel: "noopener noreferrer" }, m.wants_reply ? "Reply in Gmail" : "Open in Gmail"),
      m.alerts.map((a) => el("span", { class: "tag alert" }, a))),
    summaryNote(m),
    due && el("div", { class: "note" }, el("h3", {}, `${m.due_kind === "due" ? "Due" : "Happens"} ${due.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" })}${m.due_has_time ? `, ${clock(due)}` : ""} (${soon(due)})`),
      el("blockquote", {}, m.due_quote)),
    extra && el("p", { class: "muted meta" }, `${extra}.`),
    el("details", { class: "more", open: moreOpen, ontoggle: (e) => { moreOpen = e.target.open; } },
      el("summary", {}, `Group: ${groups[m.grp]}${m.sure || m.reviewed ? "" : " (unsure)"}. Change it or block this sender`),
      el("ul", {}, m.corrected_from ? el("li", {}, `You moved this from ${groups[m.corrected_from]} to ${groups[m.grp]}.`) : [m.reasons.map((r) => el("li", {}, r)),
        m.sorted_by === "ai" && el("li", {}, `The AI chose ${groups[m.ai_group]}. It can be wrong, so change it if it looks off.`),
        !m.sure && m.ai_group && el("li", {}, m.ai_verified ? `The AI thinks ${groups[m.ai_group]}` : "The AI's answer didn't pass the check, so it wasn't used")]),
      el("div", { class: "decide" }, el("label", {}, "Group", pick), m.from_addr && el("button", { onclick: () => block(m) }, "Block sender"))),
    el("div", { class: "body" }, m.text || "This email has no text."));
}

function summaryNote(m) {
  if (m.ai_summary) return el("div", { class: `note ${m.ai_verified ? "ai" : ""}` },
    el("h3", {}, m.ai_verified ? "Summary " : "Summary, not verified ", el("span", { class: "from-ai" }, "by AI on this computer")),
    el("p", {}, m.ai_summary),
    m.ai_verified ? el("blockquote", {}, m.ai_quote) : el("p", { class: "muted" }, "Part of this couldn't be found in the email, so read the email itself."));
  const button = el("button", { onclick: async () => {
    button.disabled = true; button.textContent = "Summarising";
    try { const updated = await api(`messages/${m.id}/summarise`, "POST"); if (state.open === m.id) drawReader(updated); if (!updated.ai_summary) toast("The AI gave no usable answer for this email."); }
    catch (e) { toast(e.message); button.disabled = false; button.textContent = "Summarise with AI"; }
  } }, "Summarise with AI");
  return el("p", { class: "meta" }, button);
}

const review = guarded(async (m, group, reviewed) => {
  const updated = await api(`messages/${m.id}/review`, "POST", { group, reviewed });
  if (state.open === m.id) drawReader(updated);
  const row = $("list").querySelector(`[data-id="${m.id}"] .tags`);
  if (row) row.replaceWith(tags(updated, "mail"));
  if (m.alerts.length) countAlerts((await api("home")).alerts);
  return updated;
});
async function correct(m, group) {
  const updated = await review(m, group, true);
  if (!updated) return;
  const name = state.setup.groups[group];
  toast(`Moved to ${name}.`, m.from_addr && `Always sort ${m.from_name} as ${name}`, guarded(async () => {
    const { changed } = await api("rules", "POST", { addr: m.from_addr, group });
    toast(`Rule saved.${changed ? ` ${plural(changed)} updated.` : ""}`);
    await refresh();
  }));
}
const block = guarded(async (m) => {
  if (!await confirmFirst(`Block ${m.from_addr}? Their stored emails are deleted from this computer and new ones are skipped. Your mailbox isn't changed.`, "Block sender")) return;
  const { removed } = await api("blocked", "POST", { addr: m.from_addr });
  state.open = null;
  toast(`Blocked. ${plural(removed)} removed from this computer.`);
  await refresh();
});

// -- activity -----------------------------------------------------------------
function drawStages(activity) {
  const run = activity.runs[0], ai = activity.ai, order = activity.stages, now = order.indexOf(activity.stage), c = activity.running ? activity.counts : run?.counts || {};
  const text = {
    connect: run ? plural(run.steps.filter((s) => s.stage === "connect" && s.level === "info").length, "mailbox").replace("mailboxs", "mailboxes") + " opened" : "",
    fetch: `${c.fetched ?? 0} of ${c.found ?? 0} fetched`,
    clean: `${plural(c.codes ?? 0, "code")} hidden, ${c.blocked ?? 0} blocked`,
    sort: `${c.sorted ?? 0} sorted, ${c.unsure ?? 0} unsure`,
    save: `${c.saved ?? 0} saved`,
  };
  const aiMode = { working: "now", problem: "problem", idle: run ? "done" : "", off: "" }[ai.state];
  const aiText = { working: `${ai.done} done, ${ai.left} to go`, problem: ai.message, idle: ai.done ? `${ai.done} summarised` : "Nothing waiting", off: "Switched off" }[ai.state];
  const stage = (key, mode, what) => el("li", { class: mode }, el("div", { class: "name" }, el("span", { class: "dot", "aria-hidden": "true" }, mode === "done" ? "✓" : mode === "problem" ? "!" : ""), STAGES[key][0],
    el("span", { class: "sr" }, mode === "now" ? "(working)" : mode === "problem" ? "(problem)" : "")), el("div", { class: "what" }, what));
  fill($("stages"), order.map((key, i) => {
    const problem = run?.steps.some((s) => s.stage === key && s.level === "problem");
    const mode = activity.running ? (i < now ? "done" : i === now ? "now" : "") : problem ? "problem" : run?.finished ? "done" : "";
    return stage(key, mode, run && (!activity.running || i < now || (i === now && i > 0)) ? text[key] : STAGES[key][1]);
  }), stage("summarise", aiMode, aiText));
  $("last-checked").textContent = activity.running ? "Checking now" : run?.finished ? `Checked ${daysAhead(date(run.finished)) === 0 ? `at ${clock(date(run.finished))}` : ago(run.finished)}` : "Not checked yet";
}

function showRuns(runs) {
  fill($("runs"), runs.length ? runs.map((run, i) => el("details", { class: "card run", open: i === 0 },
    el("summary", {}, el("b", {}, date(run.started).toLocaleString([], { dateStyle: "medium", timeStyle: "medium" })),
      el("span", { class: "muted" }, !run.finished ? "Did not finish" : `${run.ok ? "" : "Had a problem. "}${plural(run.counts.saved || 0, "new email")} in ${Math.max(0.1, run.finished - run.started).toFixed(1)} seconds`)),
    el("ol", {}, run.steps.map((s) => el("li", { class: s.level }, el("span", { class: "muted" }, date(s.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })),
      el("span", { class: "stage" }, STAGES[s.stage]?.[0] || s.stage), el("span", { class: "detail" }, s.detail)))))) : el("p", { class: "empty" }, "No checks yet."));
}

// Looks for news in the background: automatic checks and finished summaries.
async function glance() {
  let busy = false;
  if (!watching && !document.hidden) {
    try {
      const activity = await api("activity");
      busy = activity.ai.state === "working";
      $("stopped").hidden = true;
      if (activity.running) await watch();
      else {
        drawStages(activity);
        const run = activity.runs[0]?.id ?? null, work = `${activity.ai.state} ${activity.ai.done} ${activity.ai.left}`, moved = state.aiDone !== work;
        if (run !== state.lastRun) { state.lastRun = run; await loadAccounts(); await update(); } else if (moved) await update();
        state.aiDone = work;
      }
    } catch (e) {
      if (e.status === 403) return location.reload();  // it was started again
      $("stopped").textContent = e.message;
      $("stopped").hidden = false;
    }
  }
  setTimeout(glance, busy ? 4000 : 12000);
}
async function update() {
  if (state.page === "home") await showHome({ quiet: true });
  else countAlerts((await api("home")).alerts);
  if (state.page === "applications") await showApplications(true);
  if (state.page === "mail" && state.offset === 0) await showMail(false, true);
  if (state.page === "settings" && $("history").open) showRuns((await api("activity")).runs);
}

let watching = false;
async function watch() {
  if (watching) return;
  watching = true;
  try {
    const before = state.lastRun;
    let activity;
    do {
      activity = await api("activity");
      drawStages(activity);
      $("check").disabled = activity.running;
      $("check").textContent = activity.running ? "Checking" : "Check mail";
      if (activity.running) await new Promise((r) => setTimeout(r, 400));
    } while (activity.running);
    const run = activity.runs[0];
    state.lastRun = run?.id ?? null;
    if (run && before !== undefined && run.id !== before) {
      const problem = run.steps.find((s) => s.level === "problem");
      const matches = run.counts.alerts ? ` ${run.counts.alerts} matched your alerts.` : "";
      if (problem || run.counts.saved || !run.auto) toast(problem ? problem.detail : run.counts.saved ? `${plural(run.counts.saved, "new email")}.${matches}` : "No new mail.");
      await loadAccounts();
      if (state.page === "settings") await refresh(); else await update();
    }
  } catch (e) {
    toast(e.message);
    $("check").disabled = false;
    $("check").textContent = "Check mail";
  } finally { watching = false; }
}

// -- settings -----------------------------------------------------------------
async function loadAccounts() {
  const accounts = state.accounts = await api("accounts"), chosen = $("account").value;
  fill($("account"), el("option", { value: 0 }, "All mailboxes"), accounts.map((a) => el("option", { value: a.id }, a.email)));
  $("account").value = accounts.some((a) => String(a.id) === chosen) ? chosen : "0";
  $("account").hidden = accounts.length < 2;
  $("check").hidden = !accounts.length;
  return accounts;
}

async function showSettings() {
  const [accounts, { rules, blocked }, settings, ai] = [await loadAccounts(), await api("rules"), await api("settings"), await api("ai")];
  $("check-minutes").value = settings.check_minutes;
  $("files").value = settings.files;
  for (const name of ["notify", "tests", "apps", "remind"]) $(name).checked = settings[name];
  $("startup-row").hidden = settings.startup === null;
  $("startup").checked = settings.startup;
  $("ai-on").checked = settings.ai_on;
  fill($("ai-model"), ai.models.length ? ai.models.map((m) => el("option", { value: m }, m)) : el("option", { value: "" }, "Ollama isn't running"));
  $("ai-model").value = ai.chosen;
  $("ai-model").disabled = !ai.models.length;
  $("ai-note").textContent = ai.message || "Uses Ollama. Your emails don't leave this computer. Every summary must quote the email, and the quote is checked.";
  $("add-title").textContent = accounts.length ? "Connect another mailbox" : "Connect a mailbox";
  const row = (text, sub, label, run) => el("li", {}, el("div", {}, el("div", {}, text), sub && el("div", { class: "muted" }, sub)), el("button", { onclick: guarded(run), "aria-label": `${label} ${text}` }, label));
  fill($("accounts"), accounts.length ? el("ul", { class: "rows" }, accounts.map((a) => row(a.email, `${plural(a.stored)} stored. ${a.last_checked ? `Last checked ${date(a.last_checked).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}` : "Not checked yet"}.${a.paused ? " Automatic checks are paused because the sign-in was refused. Connect it again with a new app password." : ""}`, "Remove", async () => {
    if (!await confirmFirst(`Remove ${a.email}? Its saved password and ${plural(a.stored)} are deleted from this computer. The mailbox itself isn't changed.`, "Remove mailbox")) return;
    await api(`accounts/${a.id}`, "DELETE");
    await showSettings();
  }))) : el("p", { class: "empty" }, "No mailbox connected yet."));
  $("add-account").hidden = state.setup.demo;
  const names = Object.entries(rules);
  fill($("rules"), names.length ? el("ul", { class: "rows" }, names.map(([addr, group]) => row(addr, `Always ${state.setup.groups[group]}`, "Remove", async () => {
    await api("rules/remove", "POST", { addr });
    await showSettings();
  }))) : el("p", { class: "empty" }, "No rules yet."));
  fill($("blocked"), blocked.length ? el("ul", { class: "rows" }, blocked.map((addr) => row(addr, "", "Unblock", async () => {
    await api("blocked/remove", "POST", { addr });
    toast("Unblocked. New mail from them will show up again.");
    await showSettings();
  }))) : el("p", { class: "empty" }, "Nobody is blocked."));
  const total = accounts.reduce((sum, a) => sum + a.stored, 0);
  if ($("history").open) showRuns((await api("activity")).runs);
  $("storage-note").textContent = `${plural(total)}, as plain text. Anyone who can use this Windows account could read them. Emails older than ${state.setup.keep_days} days are deleted automatically.`;
}

function providerHelp() {
  const p = state.setup.providers.find((x) => x.key === $("acc-provider").value);
  $("acc-help").textContent = p?.help || "";
  $("acc-host-row").hidden = p?.key !== "other";
}

// -- start --------------------------------------------------------------------
async function start() {
  state.setup = await api("setup");
  $("demo-note").hidden = !state.setup.demo;
  fill($("group"), el("option", { value: "" }, "All groups"), Object.entries(state.setup.groups).map(([k, name]) => el("option", { value: k }, name)),
    el("optgroup", { label: "Check the sorting" }, Object.entries(CHECKS).map(([k, name]) => el("option", { value: `view:${k}` }, name))));
  fill($("acc-provider"), state.setup.providers.map((p) => el("option", { value: p.key }, p.name)));
  providerHelp();

  for (const button of document.querySelectorAll("nav button")) button.onclick = () => { state.open = null; go(button.dataset.page); };
  $("account").onchange = () => { state.offset = 0; state.open = null; refresh(); };
  $("group").onchange = () => {
    const [, check] = $("group").value.split("view:");
    Object.assign(state, { group: check ? "" : $("group").value, view: check || (CHECKS[state.view] ? "all" : state.view), offset: 0, open: null });
    refresh();
  };
  let typing;
  $("search").oninput = () => { clearTimeout(typing); typing = setTimeout(() => { Object.assign(state, { q: $("search").value, offset: 0, open: null }); refresh(); }, 250); };
  $("more").onclick = guarded(async () => { state.offset = $("list").children.length; await showMail(true); });
  $("history").ontoggle = guarded(async () => { if ($("history").open) showRuns((await api("activity")).runs); });
  $("lines-more").onclick = () => { home.all = !home.all; drawLines(); };
  $("dates-more").onclick = () => { home.dates = !home.dates; drawDates(); };
  $("stop").onclick = () => go("home");
  $("listen").onclick = () => { aloud = !aloud; $("listen").setAttribute("aria-pressed", String(aloud)); if (session.mails[session.at]) say(session.mails[session.at]); };
  document.addEventListener("keydown", (e) => {
    if (state.page !== "focus" || e.ctrlKey || e.altKey || e.metaKey || e.repeat || !session?.mails[session.at]) return;
    const run = { d: () => next(true), l: () => next(false), Escape: () => go("home") }[e.key.length === 1 ? e.key.toLowerCase() : e.key];
    if (run) { e.preventDefault(); run(); }
  });
  $("check").onclick = guarded(async () => { $("check").disabled = true; try { await api("check", "POST"); } finally { $("check").disabled = false; } await watch(); });
  $("acc-provider").onchange = providerHelp;
  $("acc-email").onchange = () => {
    const domain = $("acc-email").value.split("@")[1]?.toLowerCase();
    if (domain) $("acc-provider").value = state.setup.providers.find((p) => p.domains.includes(domain))?.key || "other";
    providerHelp();
  };
  $("add-account").onsubmit = async (event) => {
    event.preventDefault();
    const button = $("add-account").querySelector("button");
    $("acc-error").textContent = "";
    button.disabled = true; button.textContent = "Connecting";
    try {
      const added = await api("accounts", "POST", { email: $("acc-email").value, provider: $("acc-provider").value, host: $("acc-host").value, password: $("acc-password").value });
      $("add-account").reset(); providerHelp();
      toast(`Connected ${added.email}. Fetching the last ${state.setup.first_days} days.`);
      await loadAccounts();
      await go("home");
      await watch();
    } catch (e) { $("acc-error").textContent = e.message; }
    finally { $("acc-password").value = ""; button.disabled = false; button.textContent = "Connect read-only"; }
  };
  $("block-form").onsubmit = async (event) => {
    event.preventDefault();
    $("block-error").textContent = "";
    const addr = $("block-addr").value.trim();
    try {
      if (!addr) throw new Error("Type an address first.");
      if (!await confirmFirst(`Block ${addr}? Their stored emails are deleted from this computer and new ones are skipped.`, "Block")) return;
      const { removed } = await api("blocked", "POST", { addr });
      $("block-addr").value = "";
      toast(`Blocked. ${plural(removed)} removed from this computer.`);
      await showSettings();
    } catch (e) { $("block-error").textContent = e.message; }
  };
  $("keyword-form").onsubmit = async (event) => {
    event.preventDefault();
    $("keyword-error").textContent = "";
    try {
      const { added, matches } = await api("keywords", "POST", { word: $("keyword").value });
      $("keyword").value = "";
      await showHome();
      toast(`Saved. You'll get an alert when a new email mentions "${added}". ${matches ? `${plural(matches)} here already ${matches === 1 ? "does" : "do"}.` : "No email here does yet."}`);
    } catch (e) { $("keyword-error").textContent = e.message; }
  };
  $("id-form").onsubmit = async (event) => {
    event.preventDefault();
    $("id-error").textContent = "";
    try {
      const { added, matches } = await api("ids", "POST", { id: $("own-id").value });
      $("own-id").value = "";
      await watch();
      await showHome();
      toast(`Saved. You'll get a notification when a new email has ${added} in it. ${matches ? `${plural(matches)} here already ${matches === 1 ? "does" : "do"}.` : "No email here does yet."}`);
    } catch (e) { $("id-error").textContent = e.message; }
  };
  const save = (change, then) => guarded(async () => { await api("settings", "POST", change()); toast("Saved."); if (then) await then(); });
  $("files").onchange = save(() => ({ files: $("files").value }));
  $("notify").onchange = save(() => ({ notify: $("notify").checked }), showNotifyProblem);
  for (const name of ["tests", "apps", "remind"]) $(name).onchange = save(() => ({ [name]: $(name).checked }));
  $("sent").onchange = guarded(async () => {
    const on = $("sent").checked;
    await api("settings", "POST", { sent: on });
    if (on) { await watch(); await showApplications(); }
    toast(on ? "Saved. Applications you email are added from now on." : "Saved. Your sent mail isn't opened any more. The list stays as it is.");
  });
  $("apps-all").onclick = () => { apps.show = ""; drawApplications(); };
  $("app-form").onsubmit = async (event) => {
    event.preventDefault();
    $("app-error").textContent = "";
    try {
      const { id } = await api("applications", "POST", { company: $("app-company").value, role: $("app-role").value, applied: $("app-date").value });
      $("app-form").reset();
      Object.assign(apps, { show: "", open: id });
      await showApplications();
      toast("Added.");
    } catch (e) { $("app-error").textContent = e.message; }
  };
  $("startup").onchange = guarded(async () => {
    const on = $("startup").checked;
    $("startup").disabled = true;
    try {
      await api("settings", "POST", { startup: on });
      toast(on ? "It will start by itself the next time you sign in to Windows." : "It won't start by itself any more.");
    } catch (e) { $("startup").checked = !on; throw e; } finally { $("startup").disabled = false; }
  });
  $("quit").onclick = guarded(async () => {
    const again = $("startup").checked ? "It starts again the next time you sign in to Windows." : "It stays off until you start it again.";
    if (!await confirmFirst(`Stop the mail reader? Mail isn't checked and no reminders come while it's stopped. ${again}`, "Stop")) return;
    await api("stop", "POST");
    $("stopped").textContent = `The mail reader is stopped, so no alerts will come. ${again}`;
    $("stopped").hidden = false;
  });
  $("check-minutes").onchange = save(() => ({ check_minutes: Number($("check-minutes").value) }));
  $("ai-on").onchange = save(() => ({ ai_on: $("ai-on").checked }));
  $("ai-model").onchange = save(() => ({ ai_model: $("ai-model").value }));
  $("notify-test").onclick = guarded(async () => { $("notify-test").disabled = true; try { await api("notify-test", "POST"); toast("Sent. It should be in the corner of your screen."); } finally { $("notify-test").disabled = false; await showNotifyProblem(); } });
  $("wipe").onclick = guarded(async () => {
    if (!await confirmFirst("Delete every stored email from this computer? Your list of applications, groups and corrections go too. Your mailbox isn't changed, and the next check fetches recent mail again.", "Delete all")) return;
    const { removed } = await api("wipe", "POST");
    toast(`${plural(removed)} deleted from this computer.`);
    state.open = null;
    await watch();
    await showSettings();
  });

  const accounts = await loadAccounts();
  state.lastRun = undefined;
  await go(accounts.length ? "home" : "settings");
  await watch();
  await refresh();
  await followLink();
  window.addEventListener("hashchange", followLink);
  setTimeout(glance, 4000);
  await showNotifyProblem();
}

// Notifications open the page at #mail=12 or #alerts.
async function followLink() {
  const id = Number(location.hash.match(/^#mail=(\d+)$/)?.[1]);
  if (id) await openMail("all", id); else if (location.hash === "#alerts") await openMail("alerts");
  if (location.hash) history.replaceState(null, "", location.pathname);
}
start().catch((e) => toast(e.message));
