// Email text is untrusted: it only ever enters the page as text, never as HTML.

const TARGET_SECONDS = 5 * 60;
const GROUPS = [
  ["due", "Reminders"],
  ["ready", "Ready to reply"],
  ["check", "Check first"],
  ["reading", "Reading"],
  ["later", "Reminder set"],
  ["done", "Replied"],
  ["declined", "Said no"],
  ["scam", "Scam"],
  ["spam", "Spam"],
];
const VERDICT = {
  ready: "Deal.", check: "Check first.", reading: "Reading.", scam: "Scam.", spam: "Spam.", done: "Replied.",
  declined: "You said no.", later: "Later.",
};
const LOCKS = {
  sign_in: ["Don't sign in", "Sign-in is locked"],
  open_file: ["Don't open files", "Files are locked"],
  pay: ["Don't pay", "Payment is locked"],
  share_bank_or_id: ["Don't share bank or ID details", "Details are locked"],
  change_bank_details: ["Don't use the new bank details", "Bank change is locked"],
  trust_sender: ["Don't trust this address yet", "Sender is not verified"],
  agree_terms: ["Don't agree to anything yet", "Company is not verified"],
};
const TERMS = {
  brand: "Brand", compensation: "Pay", deliverables: "Work", deadline: "Deadline",
  usage_rights: "Usage rights", exclusivity: "Exclusivity", payment_terms: "Paid when",
};

const TITLE = document.title;
const FOLDABLE = ["later", "done", "declined", "scam", "spam"];
const state = { folded: new Set(JSON.parse(localStorage.getItem("folded") ?? "[]")), items: [], signals: {}, selected: null, offset: 0, edits: {}, steps: {}, replyTo: null, fresh: new Map(), shown: "" };
const $ = (id) => document.getElementById(id);
const small = matchMedia("(max-width: 1149px)");  // docked next to an email app: list first, details on click

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, body) {
  if (window.demoBackend) return window.demoBackend(path, body);  // the online demo has no server
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  const response = await fetch(`/api/${path}`, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check the fields and try again.");
  return data;
}

const serverNow = () => Date.now() / 1000 + state.offset;
const saidNo = (item) => ["decline", "later"].includes(item.answer);

// Where an email belongs: answered, put aside, or waiting for the manager.
function groupOf(item) {
  if (item.approved_at) return saidNo(item) ? "declined" : "done";
  if (item.remind_at) return item.remind_at > serverNow() ? "later" : "due";
  return taskOf(item);
}

// What a manager should do with an email, from its label and open questions.
function taskOf(item) {
  if (!item.result) return "reading";
  if (!item.result.decision) return "check";
  if (item.label === "scam") return "scam";
  if (item.open_locks.length) return "check";
  const answered = item.verifications.length || item.corrected_label;
  if (item.result.decision.needs_review && !answered) return "check";
  return item.label === "deal" ? "ready" : "spam";
}

const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;
const isDeal = (item) => Boolean(item.result?.decision) && item.label === "deal";
const waited = (item) => Math.max(0, (item.approved_at ?? serverNow()) - item.received_at);

// A scam is listed under its sender, so a real brand is never shown as the scammer.
function nameOf(item, group) {
  const sender = item.email.from_name || item.email.from_email;
  return group === "scam" ? sender : item.result?.terms.brand || sender;
}

// The problem in plain words, for the short summary in the list.
const CATCH = {
  pay_to_get_deal: "you have to pay first",
  overpayment_refund: "you have to send money back",
  credential_request: "it wants a password, code or access to the channel",
  suspicious_login: "it wants you to sign in on an unknown site",
  dangerous_file: "it comes with a risky file",
  remote_or_command: "it wants to control your computer or make you run something",
  install_to_continue: "you have to install a program to go on",
  early_bank_or_id: "it wants bank or ID details too early",
  ai_instruction: "it tries to trick the AI",
  fake_alert_or_bill: "it uses a surprise bill or a threat",
  unsafe_request: "it asks for private photos",
  account_connect: "it asks you to connect an account",
  payment_change: "the bank details have changed",
  payout_details: "it asks for bank details",
  details_in_conversation: "it asks for bank or ID details",
  unread_content: "the details are only in a file",
  software_download: "it wants you to install software",
  unclear_sender: "it does not say which company it is from",
  free_address: "a company is writing from a personal address",
};

// What they want, what they pay, and what is wrong with it: [label, text] for each line.
function summaryOf(item, group) {
  if (group === "due") return summaryOf(item, taskOf(item));
  if (group === "later") return [...summaryOf(item, taskOf(item)).slice(0, 2), ["Back", when(item.remind_at)]];
  const result = item.result;
  if (!result) return [["", "Reading it"]];
  if (!result.decision) return [["", "Could not be read. Read it yourself."]];
  const { findings, review_reasons: reasons, rule } = result.decision;
  if (group === "spam") return [[rule.startsWith("3") ? "Sells" : "No clear offer", item.email.subject]];

  const { compensation, deliverables, deadline } = result.terms;
  const lines = [];
  if (compensation || deliverables.length) lines.push(["Pay", compensation ?? "not stated"]);
  if (deliverables.length) lines.push(["Work", deliverables.join(", ")]);
  if (!lines.length) lines.push(["About", item.email.subject]);
  if (group === "scam" || group === "check") {
    const strong = findings.find((f) => kind(f) === "strong");
    const finding = (group === "scam" && strong) || findings[0];
    const problem = finding ? CATCH[finding.code] ?? state.signals[finding.code].title.toLowerCase() : reasons[0]?.toLowerCase();
    if (problem) lines.push([group === "scam" ? "Scam" : "Check", problem]);
  } else if (item.approved_at && item.meeting_at) lines.push([ANSWERS[item.answer], when(item.meeting_at)]);
  else if (item.approved_at) lines.push(["You", ANSWERS[item.answer] ?? "Replied"]);
  else if (deadline) lines.push(["Due", deadline]);
  const ours = pastWith(item);
  if (!item.approved_at && item.email.continues_deal) lines.push(ours.length && ours.every((o) => o.approved_at > item.received_at)
    ? ["Conversation", "you answered their earlier email"] : ["Reply", "they answered your last message"]);
  else if (!item.approved_at && item.email.history.length) lines.push(["Conversation", `${item.email.history.length + 1} emails from them`]);
  if (!item.approved_at && !item.email.continues_deal && pastWith(item).some(saidNo)) lines.push(["Before", "you said no to this sender"]);
  return lines;
}

// Scams and spam need no answer, so they can be folded away. The browser remembers it.
function groupTitle(key, text) {
  if (!FOLDABLE.includes(key)) return el("h2", { class: key }, text);
  return el("h2", { class: key }, el("button", {
    class: "fold", id: `fold-${key}`, "aria-expanded": String(!state.folded.has(key)), onclick: () => {
      if (!state.folded.delete(key)) state.folded.add(key);
      localStorage.setItem("folded", JSON.stringify([...state.folded]));
      renderList();
      $(`fold-${key}`).focus({ preventScroll: true });
      if (!state.folded.has(key)) document.querySelector(`.mail.${key}`)?.scrollIntoView({ block: "start" });
    },
  }, text));
}

// An unanswered email is shown inside the next one from the same sender, not as a second row.
const newerThan = (item) => item.approved_at || item.remind_at ? undefined : state.items.findLast((newer) => newer !== item
  && newer.received_at > item.received_at && newer.email.from_email.toLowerCase() === item.email.from_email.toLowerCase()
  && newer.email.history.some((m) => !m.ours && m.text === item.email.body));

function renderList() {
  const groups = Object.groupBy(state.items.filter((item) => !newerThan(item)), groupOf);
  const nodes = GROUPS.filter(([key]) => groups[key]).map(([key, title]) => [
    groupTitle(key, `${title} (${groups[key].length})`),
    state.folded.has(key) ? [] : groups[key].map((item) => el("button", {
      class: `mail ${key}${Date.now() - state.fresh.get(item.email.id) < 900 ? " sliding" : ""}`, "aria-current": String(item.email.id === state.selected), onclick: () => select(item.email.id),
    },
      el("strong", {}, state.fresh.has(item.email.id) ? el("span", { class: "new" }, "New") : null, nameOf(item, key)),
      ["due", "ready", "check", "done", "declined", "reading"].includes(key)
        ? el("span", { class: "clock", "data-id": item.email.id, title: "Time since it arrived" }) : el("span"),
      ...summaryOf(item, key).map(([label, text]) =>
        el("span", { class: ["Scam", "Check"].includes(label) ? "gist problem" : "gist", title: text }, label && el("b", {}, `${label}: `), text)),
    )),
  ]);
  const waiting = state.items.some((item) => !item.approved_at);
  $("list").replaceChildren(...(waiting ? [] : [el("p", { class: "quiet empty" }, "No new emails.")]), ...nodes.flat(2));
  document.title = state.fresh.size ? `(${state.fresh.size}) ${TITLE}` : TITLE;
  tick();
}

function tick() {
  const places = JSON.stringify(state.items.map(groupOf));
  if (state.places && places !== state.places) {  // a reminder came due
    state.places = places;
    render();
    return;
  }
  state.places = places;
  for (const node of document.querySelectorAll(".clock[data-id]")) {
    const item = state.items.find((i) => i.email.id === node.dataset.id);
    if (!item) continue;
    const seconds = waited(item);
    node.textContent = clock(seconds);
    node.classList.toggle("late", !item.approved_at && seconds > TARGET_SECONDS);
  }
}

// Split text into plain parts and marked quotes. Spacing and quote style may differ from the email.
function marked(text, findings) {
  const spots = [];
  for (const finding of findings) {
    const words = finding.quote.trim().split(/\s+/).map((w) =>
      w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/['\u2018\u2019]/g, "['\u2018\u2019]").replace(/["\u201c\u201d]/g, '["\u201c\u201d]'));
    const match = words[0] && new RegExp(words.join("\\s+"), "i").exec(text);
    if (match) spots.push({ start: match.index, end: match.index + match[0].length, finding });
  }
  const strength = { strong: 0, medium: 1, hold: 2 };
  spots.sort((a, b) => strength[kind(a.finding)] - strength[kind(b.finding)]);
  const kept = [];
  for (const spot of spots) if (kept.every((k) => spot.end <= k.start || spot.start >= k.end)) kept.push(spot);
  kept.sort((a, b) => a.start - b.start);

  const parts = [];
  let at = 0;
  for (const { start, end, finding } of kept) {
    parts.push(text.slice(at, start), el("mark", { class: kind(finding), "data-code": finding.code }, text.slice(start, end)));
    at = end;
  }
  return [...parts, text.slice(at)];
}
const kind = (finding) => state.signals[finding.code].kind;

const when = (seconds) => new Date(seconds * 1000).toLocaleString("en-US", {
  weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

// Answered emails from exactly the same address, oldest first.
const pastWith = (item) => state.items.filter((other) => other !== item && other.approved_at
  && other.received_at <= item.received_at && other.email.from_email.toLowerCase() === item.email.from_email.toLowerCase());

const said = (ours, name, text, findings = []) => el("div", { class: ours ? "said ours" : "said" },
  el("strong", {}, name), el("p", {}, ...marked(text, findings)));

// Every earlier answer to this sender, also a no. After a yes the conversation itself is shown instead.
function renderPast(item) {
  return pastWith(item).filter((other) => !item.email.history.some((m) => m.ours && m.text === other.approved_text) && (saidNo(other) || !item.email.earlier)).map((other) =>
    el("details", { class: "history", open: saidNo(other) },
      el("summary", {}, `${when(other.approved_at)}: ${saidNo(other) ? "you said no" : "you replied"} (${ANSWERS[other.answer] ?? "reply"})`),
      said(false, other.email.from_name || "Sender", other.email.body), said(true, "You", other.approved_text)));
}

// An earlier email in the conversation that nobody has answered yet. It can still get its own reply.
const waitingEmail = (item, text) => state.items.find((other) => other !== item && !other.approved_at && isDeal(other)
  && other.email.body === text && other.email.from_email.toLowerCase() === item.email.from_email.toLowerCase());

function replyButton(item) {
  const chosen = (state.replyTo ?? state.selected) === item.email.id;
  return el("button", { class: "reply-here", "aria-pressed": String(chosen), disabled: chosen, onclick: () => {
    state.replyTo = item.email.id === state.selected ? null : item.email.id;
    render();
  } }, chosen ? "Answering this one" : "Reply to this one");
}

// What was said before, oldest first, above the new message.
function renderHistory(item, findings) {
  const { email } = item;
  if (!email.earlier) return [];
  const count = email.history.length;
  return [el("details", { class: "history", open: true },
    el("summary", {}, count ? `Conversation so far (${count})` : "Conversation so far"),
    ...(count
      ? email.history.map((m) => {
        const bubble = said(m.ours, m.ours ? "You" : m.name || "Sender", m.text, findings);
        const waiting = !m.ours && waitingEmail(item, m.text);
        if (waiting) bubble.append(replyButton(waiting));
        return bubble;
      })
      : [el("div", { class: "said" }, el("p", {}, ...marked(email.earlier, findings)))])),
  ];
}

function renderEmail(item) {
  const { email, result } = item;
  const findings = result?.decision?.findings ?? [];
  const sender = email.from_name ? `${email.from_name}, ${email.from_email}` : email.from_email;
  $("email").replaceChildren(...[
    el("h2", {}, email.subject || "No subject"),
    el("p", { class: "sender" }, ...marked(sender, findings)),
    el("p", { class: "quiet" }, `To ${email.creator.name}`,
      email.creator.followers ? `, ${email.creator.followers.toLocaleString("en-US")} followers` : ""),
    email.reply_to && email.reply_to !== email.from_email
      ? el("p", { class: "quiet" }, "Replies go to ", ...marked(email.reply_to, findings)) : null,
    ...renderPast(item),
    ...renderHistory(item, findings),
    email.earlier || renderPast(item).length ? el("h3", { class: "new-message" }, "New message") : null,
    el("p", { class: "text" }, ...marked(email.body, findings)),
    !item.approved_at && email.history.some((m) => !m.ours && waitingEmail(item, m.text)) ? replyButton(item) : null,
    item.approved_at ? el("div", { class: "history" }, said(true, `You, ${when(item.approved_at)}`, item.approved_text)) : null,
    ...(email.links.length ? [el("details", { open: true }, el("summary", {}, "Where the links go"),
      ...email.links.map((link) => el("p", { class: "link" }, `${link.text || "Picture"}: `, ...marked(link.url, findings))))] : []),
    ...(email.hidden_text ? [el("details", { open: true }, el("summary", {}, "Text the reader cannot see"),
      el("p", {}, ...marked(email.hidden_text, findings)))] : []),
    ...(isDeal(item) ? [renderTerms(result.terms)] : []),
    renderFiles(item, findings),
  ].filter(Boolean));
}

async function base64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = "";
  for (let i = 0; i < bytes.length; i += 32768) text += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(text);
}

// Attachments are sent to our own server, which takes out text and links without running anything.
function renderFiles(item, findings) {
  const { email } = item;
  const error = el("p", { class: "error", role: "alert" });
  const input = el("input", { type: "file", hidden: true, onchange: () => {
    const file = input.files[0];
    if (!file) return;
    act(button, error, async () => {
      if (file.size > 5_000_000) throw new Error("Choose a file under 5 MB.");
      await api(`emails/${email.id}/files`, { name: file.name, data: await base64(file) });
    });
  } });
  const demo = window.demoBackend;
  const button = demo
    ? el("button", { onclick: () => act(button, error, () => api(`emails/${email.id}/files`, {})) }, "Check the attached file")
    : el("button", { onclick: () => input.click() }, "Check a file safely");
  if (demo && !email.attachments.length) return null;
  const read = Object.fromEntries(email.files.map((f) => [f.name, f]));
  const rows = email.attachments.map((name) => {
    const file = read[name];
    const state = !file ? "Not checked" : file.dangers.length ? "Dangerous" : file.unread ? "Could not be checked" : "Text read";
    return el("div", { class: `file ${file?.dangers.length ? "bad" : ""}` },
      el("strong", {}, ...marked(name, findings)), el("span", { class: "quiet" }, state),
      ...(file?.dangers ?? []).map((d) => el("p", { class: "error" }, d)),
      file?.unread ? el("p", {}, file.unread) : null,
      file?.links.length ? el("p", { class: "quiet" }, "Links inside: ", ...marked(file.links.join("  "), findings)) : null,
      file?.text ? el("details", {}, el("summary", {}, "Text inside"), el("p", { class: "text" }, ...marked(file.text, findings))) : null);
  });
  return el("section", { class: "files" }, el("h3", {}, "Files"), rows, error,
    el("div", { class: "buttons" }, input, item.approved_at || !item.result || (demo && !demo.sampleFile(email)) ? null : button,
      el("span", { class: "quiet" }, "The file is not run. Only its text is read.")));
}

// In a small window the email opens between the list and the panel, on request.
function showEmail(on) {
  document.body.classList.toggle("with-email", on);
  const button = $("show-email");
  button.textContent = on ? "Hide email" : "Show email";
  button.setAttribute("aria-pressed", String(on));
}

function pointTo(code, quote) {
  showEmail(true);
  document.querySelectorAll("mark.active").forEach((m) => m.classList.remove("active"));
  const target = document.querySelector(`mark[data-code="${code}"]`)
    ?? [...document.querySelectorAll("mark")].find((m) => quote.includes(m.textContent) || m.textContent.includes(quote));
  target?.classList.add("active");
  target?.scrollIntoView({ block: "center", behavior: "smooth" });
}

function explain(item, group) {
  const seconds = item.result?.seconds;
  if (group === "done" || group === "declined") return `Reply approved ${clock(waited(item))} after the email arrived.`;
  if (group === "later") return `It comes back ${when(item.remind_at)}.`;
  if (group === "reading") return "This takes a few seconds.";
  if (!item.result.decision) return `The email could not be read by ${item.result.read_by}. Read it yourself.`;
  const savedNote = item.result.saved ? " Saved result from an earlier run." : "";
  if (group === "scam") return `Do not reply.${savedNote}`;
  if (group === "spam") return `No reply needed.${savedNote}`;
  if (group === "check") return (item.email.continues_deal ? "You said yes to this sender before, but something needs a check." : item.label === "deal" ? "It looks like a deal, but something needs a check." : "Not sure what this is. Please read it yourself.") + savedNote;
  if (item.email.continues_deal) return "You said yes to this sender before. This is their next message.";
  if (savedNote) return `Saved result from an earlier run. ${item.result.read_by} read it in ${Math.round(seconds)} seconds.`;
  return `${item.result.read_by} read it in ${Math.round(seconds)} seconds.`;
}

function renderWhy(decision) {
  if (!decision.findings.length && !decision.review_reasons.length) return null;
  const quoted = new Set(decision.findings.map((f) => state.signals[f.code].title));
  const extra = decision.review_reasons.filter((r) => ![...quoted].some((title) => r.includes(title)));
  return el("section", {}, el("h3", {}, "Why"),
    el("ul", { class: "why" }, decision.findings.map((f) => el("li", {},
      el("button", { onclick: () => pointTo(f.code, f.quote) },
        state.signals[f.code].title, f.status === "unclear" ? " (not sure)" : "", el("q", {}, f.quote))))),
    extra.length ? el("ul", { class: "notes" }, extra.map((r) => el("li", {}, r))) : null);
}

function renderLocks(item) {
  const done = item.verifications.map((v) => el("p", { class: "lock done" },
    `${LOCKS[v.action][1].replace(/ (is|are) (locked|not verified)/, "")} checked with ${v.person}, ${v.contact}`));
  const open = item.open_locks.map((action) => {
    const error = el("p", { class: "error", role: "alert" });
    return el("details", { class: "lock" }, el("summary", {}, `${LOCKS[action][0]}. Checked it?`),
      el("form", { onsubmit: (event) => {
        event.preventDefault();
        const form = new FormData(event.target);
        act(event.submitter, error, () => api(`emails/${item.email.id}/verify`, { action, ...Object.fromEntries(form) }),
          () => delete state.edits[item.email.id]);
      } },
        el("p", {}, "Contact the company through its official website, not through this email."),
        el("label", {}, "Who did you talk to?", el("input", { name: "person", required: true, autocomplete: "off" })),
        el("label", {}, "Phone or address you found yourself", el("input", { name: "contact", required: true, autocomplete: "off" })),
        error, el("div", { class: "buttons" }, el("button", { class: "main-button" }, "I checked it"))));
  });
  return open.length || done.length ? el("section", {}, el("h3", {}, "Before you act"), open, done) : null;
}

function renderTerms(terms) {
  const rows = Object.entries(TERMS).flatMap(([key, name]) => {
    const value = Array.isArray(terms[key]) ? terms[key].join(", ") : terms[key];
    return [el("dt", {}, name), el("dd", { class: value ? "" : "missing" }, value || "Not stated")];
  });
  return el("section", { class: "offer" }, el("h3", {}, "The offer"), el("dl", {}, rows));
}

const ANSWERS = {
  meeting: "Video meeting", call: "Phone call",
  go_ahead: "Go ahead", info: "More info", negotiate: "Negotiate pay", date: "Change the date",
  decline: "Just no", later: "Maybe later",
};
const REQUESTS = {
  negotiate: ["What pay do you want to ask for?", "$3,000"],
  date: ["What date would work?", "the first week of March"],
};

// The samples are reserved for examples, so they can never reach a real person.
const TALKS = {
  meeting: ["Meeting link", "https://meet.example/mia-torres", "Leave it empty to ask them for a link."],
  call: ["Your phone number", "+1 202-555-0142", "Leave it empty to ask for their number."],
};

// A time, and the link or number to share. These are put into the reply exactly as typed.
function renderTalk(item, kind, send, error, back) {
  const [name, sample, hint] = TALKS[kind];
  const time = el("input", { type: "datetime-local", name: "time", required: true, min: localTime(new Date()) });
  const contact = el("input", { name: "contact", type: kind === "meeting" ? "url" : "tel", maxLength: 300, autocomplete: "off",
    value: localStorage.getItem(`contact-${kind}`) ?? sample, oninput: () => { note.textContent = noteFor(); } });
  const noteFor = () => contact.value === sample ? `This is a made-up sample. Put in your own once and it is remembered. ${hint}` : hint;
  const note = el("p", { class: "quiet" }, noteFor());
  return el("section", {}, el("h3", {}, ANSWERS[kind]),
    el("form", { class: "request", onsubmit: (event) => {
      event.preventDefault();
      const at = new Date(time.value);
      const text = at.toLocaleString("en-US", { weekday: "long", month: "long", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
      if (contact.value) localStorage.setItem(`contact-${kind}`, contact.value);
      send(event.submitter, kind, text, { contact: contact.value, meeting_at: at.getTime() / 1000 });
    } },
      el("label", {}, "When?", time), el("label", {}, name, contact), note, error,
      el("div", { class: "buttons" }, el("button", { class: "main-button" }, "Write the reply"), el("button", { type: "button", onclick: back }, "Back"))));
}

const localTime = (date) => new Date(date - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);

// A calendar file, so the proposed time is not forgotten. Nothing is sent to a calendar service.
function saveToCalendar(item) {
  const stamp = (seconds) => new Date(seconds * 1000).toISOString().replace(/[-:]|\.\d+/g, "");
  const clean = (text) => text.replace(/[\\;,]/g, "\\$&").replace(/\s*\n\s*/g, " ");
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Reply in 5//EN", "BEGIN:VEVENT", `UID:${item.email.id}@reply-in-5`,
    `DTSTAMP:${stamp(Date.now() / 1000)}`, `DTSTART:${stamp(item.meeting_at)}`, `DTEND:${stamp(item.meeting_at + 1800)}`, "STATUS:TENTATIVE",
    `SUMMARY:${clean(`${ANSWERS[item.answer]} with ${nameOf(item)} (not confirmed yet)`)}`, ...(item.contact ? [`LOCATION:${clean(item.contact)}`] : []),
    "END:VEVENT", "END:VCALENDAR"];
  const url = URL.createObjectURL(new Blob([lines.join("\r\n")], { type: "text/calendar" }));
  el("a", { href: url, download: "meeting.ics" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

// Put an email aside and get it back at the chosen time.
function renderReminder(item) {
  if (item.approved_at || !item.result || item.label === "scam") return null;
  const error = el("p", { class: "error", role: "alert" });
  const set = (button, at) => act(button, error, () => api(`emails/${item.email.id}/remind`, { at }));
  if (item.remind_at) {
    const due = item.remind_at <= serverNow();
    return el("section", {}, el("h3", {}, "Reminder"),
      el("p", {}, due ? "You asked to see this email again now." : `Set for ${when(item.remind_at)}.`), error,
      el("div", { class: "buttons", style: "margin-top: 8px" }, el("button", { onclick: (e) => set(e.target, null) }, due ? "Done, remove reminder" : "Bring it back now")));
  }
  const inHours = (hours) => serverNow() + hours * 3600;
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate() + 1);
  tomorrow.setHours(9, 0, 0, 0);
  const time = el("input", { type: "datetime-local", required: true, min: localTime(new Date()), "aria-label": "Another time" });
  return el("section", {}, el("details", { class: "remind" }, el("summary", {}, "Remind me later"),
    el("div", { class: "buttons" },
      el("button", { onclick: (e) => set(e.target, inHours(1)) }, "In 1 hour"),
      el("button", { onclick: (e) => set(e.target, inHours(3)) }, "In 3 hours"),
      el("button", { onclick: (e) => set(e.target, tomorrow.getTime() / 1000) }, "Tomorrow 9 AM")),
    el("form", { onsubmit: (event) => { event.preventDefault(); set(event.submitter, new Date(time.value).getTime() / 1000); } },
      time, el("button", {}, "Set")), error));
}

// Yes or no first, then what kind. Nothing is written before that.
function renderQuestion(item, send, error) {
  const id = item.email.id;
  const step = state.steps[id];
  const go = (next) => () => { if (next) state.steps[id] = next; else delete state.steps[id]; render(); };
  if (TALKS[step]) return renderTalk(item, step, send, error, go("yes"));
  const back = (to) => el("button", { onclick: go(to) }, "Back");
  const choice = (key) => el("button", { onclick: REQUESTS[key] || TALKS[key] ? go(key) : (event) => send(event.target, key) }, ANSWERS[key]);

  if (REQUESTS[step]) {
    const [question, example] = REQUESTS[step];
    const request = el("input", { name: "request", required: true, maxLength: 100, placeholder: example, autocomplete: "off",
      value: state.edits[id] ?? "", oninput: (event) => { state.edits[id] = event.target.value; } });
    return el("section", {}, el("h3", {}, ANSWERS[step]),
      el("form", { class: "request", onsubmit: (event) => { event.preventDefault(); send(event.submitter, step, request.value); } },
        el("label", {}, question, request), error,
        el("div", { class: "buttons" }, el("button", { class: "main-button" }, "Write the reply"), back("yes"))));
  }
  if (step === "yes") return el("section", {}, el("h3", {}, "Yes. What do you want to say?"),
    el("div", { class: "answers" }, ["go_ahead", "info", "negotiate", "date", "meeting", "call"].map(choice)), error, back());
  if (step === "no") return el("section", {}, el("h3", {}, "No. What do you want to say?"),
    el("div", { class: "answers" }, ["decline", "later"].map(choice)), error, back());

  const locked = item.open_locks.length > 0;  // until it is checked, the only safe yes is the verification note
  return el("section", {}, el("h3", {}, "Do you want this deal?"),
    el("div", { class: "answers" },
      el("button", { class: "main-button", onclick: locked ? (event) => send(event.target, "info") : go("yes") }, "Yes"),
      el("button", { onclick: go("no") }, "No")),
    error, locked && el("p", { class: "quiet" }, "Yes writes a safe reply first, because something needs a check."));
}

function renderReply(item) {
  const id = item.email.id;
  if (item.approved_at) return el("section", {}, el("h3", {}, `Your reply: ${ANSWERS[item.answer] ?? "approved"}`),
    el("p", { class: "lock done", style: "white-space: pre-wrap" }, item.approved_text),
    item.meeting_at ? el("div", { class: "buttons", style: "margin-top: 10px" }, el("button", { onclick: () => saveToCalendar(item) }, "Save to calendar"),
      el("span", { class: "quiet" }, `${when(item.meeting_at)}, not confirmed yet.`)) : null);
  const error = el("p", { class: "error", role: "alert" });
  const send = (button, value, request = "", talk = {}) => {
    act(button, error, () => api(`emails/${id}/answer`, { answer: value, request, ...talk }), () => { delete state.edits[id]; delete state.steps[id]; });
  };
  const changeAnswer = el("button", { onclick: (event) => send(event.target, null) }, "Change answer");
  const reply = item.reply;
  if (!reply && item.answer) return el("section", {}, el("h3", {}, "Your reply"), el("p", { role: "status" }, "Writing the reply..."),
    error, el("div", { class: "buttons", style: "margin-top: 10px" }, changeAnswer));
  if (!reply) return renderQuestion(item, send, error);

  const draft = el("textarea", { id: "draft", value: state.edits[id] ?? reply.body, oninput: (e) => {
    state.edits[id] = e.target.value;
    error.textContent = "";
    button.textContent = "Approve and copy";
    confirmed = false;
  } });
  let confirmed = false;
  const button = el("button", { class: "main-button", onclick: () => act(button, error,
    async () => {
      const result = await api(`emails/${id}/approve`, { text: draft.value, checked: confirmed });
      await navigator.clipboard?.writeText(draft.value).catch(() => {});
      return result;
    }, null,
    () => { confirmed = true; button.textContent = "It's correct, approve"; }) }, "Approve and copy");
  return el("section", {},
    el("h3", {}, el("label", { htmlFor: "draft" }, (reply.kind === "verify" ? "Safe reply while you check" : ANSWERS[item.answer] + (reply.kind === "basic" ? ", written without AI" : "")))),
    draft, error, el("div", { class: "buttons" }, button, changeAnswer, el("span", { class: "quiet" }, "Nothing is sent for you.")));
}

function renderCorrection(item) {
  if (item.approved_at || !item.result?.decision) return null;
  const error = el("p", { class: "error", role: "alert" });
  return el("div", { class: "correct" }, el("p", { class: "quiet" }, "Wrong? Change it to"),
    el("div", { class: "buttons", style: "margin-top: 8px" }, ["deal", "spam", "scam"].filter((l) => l !== item.label).map((label) =>
      el("button", { onclick: (event) => act(event.target, error, () => api(`emails/${item.email.id}/label`, { label }),
        () => delete state.edits[item.email.id]) }, label[0].toUpperCase() + label.slice(1)))), error);
}

function renderAssistant(item) {
  const place = groupOf(item);
  const group = place === "due" ? taskOf(item) : place;
  const decision = item.result?.decision;
  const deal = isDeal(item);
  $("assistant").replaceChildren(...[
    el("div", { class: `verdict ${group === "ready" ? "deal" : group}` },
      el("div", { class: "panel-buttons" },
        el("button", { id: "show-email", "aria-pressed": String(document.body.classList.contains("with-email")),
          onclick: () => showEmail(!document.body.classList.contains("with-email")) },
          document.body.classList.contains("with-email") ? "Hide email" : "Show email"),
        el("button", { onclick: () => select(null) }, "Close")),
      el("h2", {}, VERDICT[group]), el("p", {}, explain(item, group))),
    item.email.id === state.replyTo && el("section", { class: "reply-note" },
      el("p", {}, item.approved_at ? "You answered their earlier email: " : "You are answering their earlier email: ", el("b", {}, item.email.subject)),
      el("button", { onclick: () => { state.replyTo = null; render(); } }, "Go to the newest email")),
    decision && !item.approved_at && renderWhy(decision),
    deal && renderLocks(item),
    deal && renderReply(item),
    deal && renderTerms(item.result.terms),  // only visible while the email is hidden
    renderReminder(item),
    renderCorrection(item),
  ].filter(Boolean));
}

// Run a button's action, show what went wrong next to it, then refresh.
async function act(button, error, action, onDone, onFail) {
  error.textContent = "";
  button.disabled = true;
  try {
    await action();
    onDone?.();
    await refresh(true);
  } catch (failure) {
    error.textContent = failure.message;
    onFail?.();
  } finally {
    button.disabled = false;
  }
}

function select(id) {
  state.replyTo = null;
  state.fresh.delete(id);
  state.selected = small.matches && state.selected === id ? null : id;
  render();
  showSelected();
  if (small.matches) scrollTo(0, 0);
  $("email").scrollTop = $("assistant").scrollTop = 0;
}

const showSelected = () => document.querySelector('.mail[aria-current="true"]')?.scrollIntoView({ block: "nearest" });

function render() {
  renderList();
  const item = state.items.find((i) => i.email.id === state.selected);
  document.body.classList.toggle("open", Boolean(item));
  if (!item) {
    $("email").replaceChildren(el("p", { class: "quiet" }, state.arriving ? "Emails are coming in. Click one to open it." : "Click Start to receive emails."));
    $("assistant").replaceChildren();
    return;
  }
  renderEmail(item);
  renderAssistant(state.items.find((i) => i.email.id === state.replyTo) ?? item);
}

async function refresh(force = false) {
  const data = await api("inbox");
  state.offset = data.now - Date.now() / 1000;
  state.signals = data.signals;
  showFeed(data.arriving);
  showGmail(data.gmail);
  const text = JSON.stringify(data.items);
  if (!force && text === state.shown) return;  // keep what the manager is typing
  const before = JSON.stringify(state.items.find((i) => i.email.id === state.selected));
  state.shown = text;
  const known = new Set(state.items.map((i) => i.email.id));
  if (state.loaded) for (const { email } of data.items) if (!known.has(email.id)) state.fresh.set(email.id, Date.now());
  for (const id of state.fresh.keys()) if (!data.items.some((i) => i.email.id === id)) state.fresh.delete(id);
  state.items = data.items.toSorted((a, b) => a.received_at - b.received_at);
  const selected = state.items.find((i) => i.email.id === state.selected);
  for (const item of state.items) if (newerThan(item)) state.fresh.delete(item.email.id);
  const newer = selected && newerThan(selected);
  if (newer) {  // another email from the same sender came in: keep what the manager was doing
    if (selected.answer || state.steps[selected.email.id]) state.replyTo = selected.email.id;
    state.selected = newer.email.id;
    state.fresh.delete(newer.email.id);
  }
  if (!small.matches && !selected && !state.loaded) {
    const order = GROUPS.map(([key]) => key);
    state.selected = state.items.filter((item) => !newerThan(item) && !item.approved_at).toSorted((a, b) => order.indexOf(groupOf(a)) - order.indexOf(groupOf(b)))[0]?.email.id;
  }
  state.loaded = true;
  const after = JSON.stringify(state.items.find((i) => i.email.id === state.selected));
  if (force || before !== after) render(); else renderList();
}

// Practice emails keep arriving until Stop is pressed.
function showFeed(arriving) {
  state.arriving = arriving;
  $("feed").textContent = arriving ? "Stop" : "Start";
  $("feed-note").textContent = arriving ? "Practice emails arriving (saved results)" : "Practice emails are paused";
  document.body.classList.toggle("arriving", arriving);
}

// Gmail: read only, and only emails with one label. Hidden until a Google client file is set up.
function showGmail(gmail) {
  state.gmail = gmail.running;
  $("gmail").hidden = !gmail.available;
  if (!$("gmail").disabled) $("gmail").textContent = gmail.running ? "Stop Gmail" : "Connect Gmail";
  const note = gmail.running ? "Gmail: new emails labelled “Reply in 5”" : gmail.problem ?? state.gmailProblem ?? "";
  $("gmail-note").hidden = !note || !gmail.available;
  $("gmail-note").textContent = note;
}

$("gmail").addEventListener("click", async (event) => {
  const button = event.target;
  state.gmailProblem = null;
  button.disabled = true;
  if (!state.gmail) button.textContent = "Waiting for Google...";
  try {
    await api("gmail", { running: !state.gmail });
  } catch (failure) {
    state.gmailProblem = failure.message;
  } finally {
    button.disabled = false;
    await refresh();
  }
});
$("feed").addEventListener("click", async (event) => {
  event.target.disabled = true;
  try {
    showFeed((await api("feed", { running: !state.arriving })).arriving);
    await refresh();
  } catch (failure) {
    $("feed-note").textContent = failure.message;
  } finally { event.target.disabled = false; }
});
$("add").addEventListener("click", () => $("add-dialog").showModal());
$("add-dialog").querySelector("[data-close]").addEventListener("click", () => $("add-dialog").close());
$("add-dialog").querySelector("form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.target;
  const f = Object.fromEntries(new FormData(form));
  act(event.submitter, form.querySelector(".error"), async () => {
    const creator = { name: f.creator, platform: f.platform, niche: f.niche, followers: f.followers ? Number(f.followers) : null };
    if (f.original.size > 10_000_000) throw new Error("Choose a file under 10 MB.");
    const item = f.original.size ? await api("originals", { creator, data: await base64(f.original), earlier: f.earlier }) : await api("emails", {
      creator, from_name: f.from_name, from_email: f.from_email, subject: f.subject, body: f.body, earlier: f.earlier,
    });
    state.selected = item.email.id;
  }, () => {
    $("add-dialog").close();
    setTimeout(showSelected, 300);
    $("typed").disabled = false;
    ["original", "from_name", "from_email", "subject", "body", "earlier"].forEach((name) => { form.elements[name].value = ""; });
  });
});
$("add-dialog").querySelector("[name=original]").addEventListener("change", (event) => {
  $("typed").disabled = event.target.files.length > 0;
});
// Only for filming a demo again: open the page with ?demo.
$("restart").hidden = !new URLSearchParams(location.search).has("demo");
$("restart").addEventListener("click", async (event) => {
  event.target.disabled = true;
  try { await api("restart", {}); state.edits = {}; state.steps = {}; state.replyTo = null; await refresh(true); } finally { event.target.disabled = false; }
});

small.addEventListener("change", () => refresh(true));
state.selected = decodeURIComponent(location.hash.slice(1)) || null;  // link straight to one email
await refresh(true);
setInterval(tick, 1000);
setInterval(() => refresh().catch(() => {}), 1500);
