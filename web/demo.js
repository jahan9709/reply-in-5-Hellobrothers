// The online demo. It stands in for the server: saved results only, no AI, nothing leaves the browser.
// docs/data.json is made by `python -m triage.demo` with the same code as the real app.
window.demoBackend = (() => {
  const wait = () => 3000 + Math.random() * 3000;
  const loading = fetch("data.json").then((r) => r.json());
  const entries = new Map();
  let data, timer = null;

  const now = () => Date.now() / 1000;
  const plain = (text) => text.replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/\s+/g, " ").trim().toLowerCase();
  const figures = (text) => new Set((text.match(/\d[\d,.]*\d|\d/g) ?? []).map((n) => n.replaceAll(",", "").replace(/\.$/, "")));
  const sourceOf = ({ email, request, contact }) => JSON.stringify([email.from_name, email.from_email, email.reply_to, email.subject,
    email.attachments, email.earlier, email.body, email.hidden_text, email.links, email.files, request, contact]);

  function arrive(entry) {
    const copy = structuredClone(entry);
    copy.item.received_at += now();  // saved as seconds before now
    if (copy.item.approved_at) copy.item.approved_at += now();
    entries.set(copy.item.email.id, copy);
    // Answers given before this email came in belong in its conversation.
    for (const { item } of entries.values()) if (item.approved_at) addToLaterEmails(item);
  }

  function next() {
    const entry = data.arriving.find((e) => !entries.has(e.item.email.id));
    if (!entry) return stop();
    arrive(entry);
    timer = setTimeout(next, wait());
  }

  function stop() {
    clearTimeout(timer);
    timer = null;
  }

  function write(entry) {
    const { item } = entry;
    const reply = ["decline", "later"].includes(item.answer) || !item.open_locks.length
      ? entry.replies[item.contact ? `${item.answer}+contact` : item.answer] : entry.verify[item.open_locks.join(",")];
    item.reply = { ...reply, body: reply.body.replace("{{request}}", () => item.request).replace("{{contact}}", () => item.contact) };
  }

  // An answer to an earlier email goes into the conversation of the emails that came after it.
  function addToLaterEmails(answered) {
    for (const { item } of entries.values()) {
      const { email } = item;
      const at = email.history.findIndex((m) => !m.ours && m.text === answered.email.body);
      if (item === answered || item.approved_at || at < 0 || email.history[at + 1]?.ours
        || email.from_email !== answered.email.from_email) continue;
      email.history.splice(at + 1, 0, { ours: true, name: "", text: answered.approved_text });
      email.earlier = email.history.map((m) => `${m.ours ? "Manager (us)" : m.name || "Sender"}: ${m.text}`).join("\n\n");
      email.continues_deal ||= !["decline", "later"].includes(answered.answer);
      Object.assign(item, { answer: null, reply: null });
    }
  }

  const actions = {
    answer(entry, { answer, request = "", contact = "", meeting_at = null }) {
      const talk = ["meeting", "call"].includes(answer);
      const asks = talk || ["negotiate", "date"].includes(answer);
      if (asks && !request.trim()) throw new Error("Write what you want to ask for");
      Object.assign(entry.item, { answer, request: asks ? request.trim() : "",
        contact: talk ? contact.trim() : "", meeting_at: talk ? meeting_at : null, reply: null });
      if (answer) write(entry);
    },
    verify(entry, { action, person, contact }) {
      const { item } = entry;
      if (person.trim().length < 2 || contact.trim().length < 5) throw new Error("Enter who you spoke to and the contact you used");
      if (plain(sourceOf(item)).includes(plain(contact))) {
        throw new Error("That contact is in the email itself. Find one on the company's official website");
      }
      item.verifications.push({ action, person, contact, at: now() });
      item.open_locks = item.open_locks.filter((lock) => lock !== action);
      if (item.answer) write(entry);
    },
    label({ item }, { label }) {
      const original = item.result.decision.label;
      Object.assign(item, { corrected_label: label === original ? null : label, label, answer: null, reply: null });
    },
    approve({ item }, { text, checked }) {
      if (!text.trim()) throw new Error("The reply is empty");
      const known = figures(sourceOf(item));
      const added = [...figures(text)].filter((n) => !known.has(n));
      if (added.length && !checked) throw new Error(added.map((n) => `Number not in the email: ${n}`).join("; "));
      Object.assign(item, { approved_at: now(), approved_text: text, remind_at: null });
      addToLaterEmails(item);
    },
    remind({ item }, { at }) {
      if (at !== null && at <= now()) throw new Error("Choose a time in the future");
      item.remind_at = at;
    },
    files(entry, _, id) {
      const before = entry.item.received_at;
      Object.assign(entry, structuredClone(data.checked[id]));
      entry.item.received_at = before;
    },
  };

  async function backend(path, body) {
    if (!data) {
      data = await loading;
      if (!entries.size) data.before.forEach(arrive);
    }
    if (path === "feed") {
      if (body.running && !timer) next();
      if (!body.running) stop();
      return { arriving: Boolean(timer) };
    }
    const [, id, action] = path.split("/");
    if (action) {
      const entry = entries.get(id);
      actions[action](entry, body, id);
      return structuredClone(entry.item);
    }
    return { now: now(), signals: data.signals, items: structuredClone([...entries.values()].map((e) => e.item)),
      arriving: Boolean(timer), gmail: { available: false, running: false, problem: null } };
  }
  backend.sampleFile = (email) => data.checked[email.id] && !email.files.length;
  return backend;
})();

document.getElementById("add").hidden = true;
const about = document.createElement("p");
about.className = "quiet demo-note";
about.textContent = "Online demo: made-up emails with saved results. Nothing is sent. Reload to start over.";
document.querySelector("#sidebar h1").after(about);
