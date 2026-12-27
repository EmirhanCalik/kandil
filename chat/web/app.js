import { freshen, render } from "./render.js";

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
};
const icon = (name, cls) => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", cls ? `i ${cls}` : "i");
  svg.setAttribute("aria-hidden", "true");
  svg.append(document.createElementNS("http://www.w3.org/2000/svg", "use"));
  svg.firstChild.setAttribute("href", `#i-${name}`);
  return svg;
};
const REACH = {
  off: "Yazdıkların bu bilgisayarda kalır.",
  internet: "Model internette arama yapabilir. Aramalar, sorular ve açtığı adresler dışarı gider.",
  files: "Model Kandil klasörünü okuyup değiştirebilir. İnternete çıkmaz.",
  "internet files": "Model internete çıkabilir ve Kandil klasörünü kullanabilir. O klasöre özel dosya koyma, dışarı sızabilir.",
  chrome: "Model kendi Chrome'unda iş yapar. Onay verince bütün sekmelerini ve açık hesaplarını kullanabilir.",
  computer: "Fare ve klavye modelde, ekrandaki her şeyi okuyabilir. Durdurmak için Esc'e bas.",
};
const IDEAS = [
  { icon: "paper", label: "Belge özetle", text: "Bu belgeyi kısaca özetle.", pick: true },
  { icon: "code", label: "Kod yazdır", text: "Şunu yapan bir program yaz: " },
  { icon: "brush", label: "Resim çizdir", text: "Şunu çiz: ", draws: true },
  { icon: "brush", label: "Fotoğraf düzenle", text: "Bu resimde şunu değiştir: ", pick: true, edits: true },
  { icon: "globe", label: "İnternette araştır", text: "İnternette şunu araştır: ", mode: "internet" },
  { icon: "chrome", label: "Chrome'da bir iş yap", text: "Chrome'umda şunu yap: ", mode: "chrome" },
  { icon: "mouse", label: "Windows'ta bir iş yap", text: "Bilgisayarımda şunu yap: ", mode: "computer" },
];
const MAX_FILE = 25 * 1024 * 1024;

let chat = { id: null, used: null };   // the open chat
let chats = [];
let modes = ["off"];
let missing = [];                      // permissions whose Chrome extension is not installed
let files = [];                        // waiting to be sent: { name, data }
const SHAPES = [["square", "Kare"], ["wide", "Yatay"], ["tall", "Dikey"]];
let live = null;                       // the answer being written: { id, view, again }, or a picture drawn once more: { id, view, redraw }
let editing = null;                    // the last question is being changed: { files, before }
let opening = 0;                       // counts the chats opened: a slow older one must not replace a newer one
let found = { words: "", ids: [] };    // chats with these words inside
let engine = "loading";

// ------------------------------------------------------------------ the logo
//   open   the model is loading: a light runs along the outline, the inside is empty
//   rest   ready: filled, still
//   think  it turns by a third again and again: after each turn it looks upright, so it can always stop
//   write  a shine passes over it
//   work   a tool is running: it turns faster
const logo = $("logo");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const SPRING = getComputedStyle(document.documentElement).getPropertyValue("--spring");
const TURN = { think: 1500, work: 750 };
let turning = null;                    // the running turn

function turnOnce(duration) {
  turning = logo.firstChild.animate({ rotate: ["0deg", "120deg"] }, { duration, easing: SPRING });
  return turning.finished;
}

async function turn(once) {
  if (turning || calm.matches || document.hidden) return;
  try {
    if (once) await turnOnce(900);
    while (TURN[logo.dataset.state] && !document.hidden && !calm.matches) await turnOnce(TURN[logo.dataset.state]);
  } catch {
    // cut off: motion was switched off in the middle of a turn
  }
  turning = null;
}

document.addEventListener("visibilitychange", () => turn());
calm.addEventListener("change", () => (calm.matches ? turning?.cancel() : turn()));

function light() {
  if (document.body.dataset.reach !== mode()) turn(true);       // a new colour gives it a push
  document.body.dataset.reach = mode();
}

function mood() {
  logo.dataset.state = engine === "loading" ? "open" : live && live.id === chat.id ? live.view.phase : "rest";
  turn();
}

// Changes the page; the logo glides from its old place to its new one.
function move(change, kind = "moving") {
  if (!document.startViewTransition || document.hidden || calm.matches) return change();
  const root = document.documentElement;
  root.classList.add(kind);
  const transition = document.startViewTransition(change);
  transition.ready.catch(() => {});                  // a newer move took over
  const over = () => root.classList.remove(kind);
  transition.finished.then(over, over);
}

// ------------------------------------------------------------------ server
async function call(path, body) {
  const r = await fetch(path, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error ?? "Beklenmeyen bir hata oldu. Tekrar dene.");
  return data;
}

// The window is a Chrome of its own without accounts: links open in the browser the user works with.
function openLink(e) {
  const link = e.target.closest?.(".md a[href]");
  if (!link || e.button > 1 || !/^https?:/i.test(link.href)) return;
  e.preventDefault();
  call("/api/open", { url: link.href }).catch((error) => toast(explain(error)));
}
document.addEventListener("click", openLink);
document.addEventListener("auxclick", openLink);

const explain = (e) => (e instanceof TypeError ? "Sohbet programına ulaşılamıyor. Pencereyi kapatıp yeniden aç." : e.message);

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 7000);
}

async function refreshState() {
  let s;
  try {
    s = await call("/api/state");
  } catch (e) {
    s = { state: "failed", error: explain(e) };
  }
  engine = s.state;
  mood();
  $("state").dataset.state = s.state;
  $("state-text").textContent = {
    ready: s.kind === "vision" ? "Hazır, resim okuyabiliyor" : "Hazır", loading: "Model açılıyor", stopped: "Model kapalı",
    drawing: "Resim çiziyor",
  }[s.state] ?? s.error;
  $("state").title = s.model ?? "";
  if (s.modes) {
    modes = s.modes;
    missing = s.missing;
    document.body.classList.toggle("draws", s.draws);
    document.body.classList.toggle("edits", s.edits);
    showMode();
  }
  setTimeout(refreshState, ["loading", "drawing"].includes(s.state) ? 1000 : 4000);
}

// ------------------------------------------------------------------ list of chats
async function refreshChats() {
  try {
    chats = await call("/api/chats");
  } catch (e) {
    return toast(explain(e));
  }
  showChats();
}

function dayName(seconds) {
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  const days = Math.ceil((start.getTime() / 1000 - seconds) / 86400);
  if (days <= 0) return "Bugün";
  if (days === 1) return "Dün";
  return days <= 7 ? "Bu hafta" : "Daha eski";
}

function showChats() {
  const wanted = $("find").value.trim().toLocaleLowerCase("tr");
  const inside = found.words === wanted ? found.ids : [];
  const shown = chats.filter((c) => c.title.toLocaleLowerCase("tr").includes(wanted) || inside.includes(c.id));
  const nav = $("chats");
  nav.replaceChildren();
  let group = "";
  let n = 0;
  for (const c of shown) {
    const day = c.pinned ? "Sabitlenenler" : dayName(c.updated);
    if (day !== group) nav.append(el("h2", "", (group = day)));
    const row = el("div", c.id === chat.id ? "chat on" : "chat");
    const open = el("button", "open", c.title);
    open.type = "button";
    open.title = c.title;
    if (c.id === chat.id) open.setAttribute("aria-current", "true");
    open.addEventListener("click", () => openChat(c.id));
    row.style.setProperty("--n", n++);
    const pin = el("button", c.pinned ? "act pinned" : "act");
    pin.append(icon("pin"));
    pin.title = c.pinned ? "Sabitlemeyi kaldır" : "Sabitle";
    pin.setAttribute("aria-label", pin.title);
    pin.type = "button";
    pin.addEventListener("click", () => pinChat(c));
    const rename = el("button", "act");
    rename.append(icon("pen"));
    rename.title = "Adlandır";
    rename.setAttribute("aria-label", "Adlandır");
    rename.type = "button";
    rename.addEventListener("click", () => renameChat(c));
    const remove = el("button", "act");
    remove.append(icon("bin"));
    remove.title = "Sil";
    remove.setAttribute("aria-label", "Sil");
    remove.type = "button";
    remove.addEventListener("click", () => deleteChat(c));
    row.append(open, pin, rename, remove);
    nav.append(row);
  }
  if (!shown.length) nav.append(el("p", "", wanted ? "Bunu içeren sohbet yok." : "Sohbetlerin burada görünecek."));
}

let findTimer;
function search() {
  showChats();
  clearTimeout(findTimer);
  const words = $("find").value.trim().toLocaleLowerCase("tr");
  if (!words) return;
  findTimer = setTimeout(async () => {
    const ids = await call("/api/find", { q: $("find").value }).catch(() => []);
    if ($("find").value.trim().toLocaleLowerCase("tr") !== words) return;
    found = { words, ids };
    showChats();
  }, 250);
}

function ask({ title, text, yes, value }) {
  $("ask-title").textContent = title;
  $("ask-text").textContent = text ?? "";
  $("ask-text").hidden = !text;
  $("ask-yes").textContent = yes;
  $("ask-input").hidden = value === undefined;
  $("ask-input").value = value ?? "";
  $("ask").returnValue = "no";
  $("ask").showModal();
  if (value !== undefined) $("ask-input").select();
  return new Promise((resolve) => {
    $("ask").addEventListener("close", () => resolve($("ask").returnValue === "yes" ? ($("ask-input").value || true) : null), { once: true });
  });
}
// Enter in the name field must mean "save", not the first button of the form
$("ask-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    $("ask").close("yes");
  }
});

async function renameChat(c) {
  const title = await ask({ title: "Sohbeti adlandır", yes: "Kaydet", value: c.title });
  if (typeof title !== "string") return;
  try {
    const r = await call("/api/rename", { chat: c.id, title });
    if (c.id === chat.id) $("title").textContent = r.title;
  } catch (e) {
    toast(explain(e));
  }
  refreshChats();
}

async function pinChat(c) {
  try {
    await call("/api/pin", { chat: c.id, on: !c.pinned });
  } catch (e) {
    toast(explain(e));
  }
  refreshChats();
}

async function deleteChat(c) {
  if (!(await ask({ title: "Sohbet silinsin mi?", text: `"${c.title}" ve içindeki resimler kalıcı olarak silinir.`, yes: "Sil" }))) return;
  try {
    await call("/api/delete", { chat: c.id });
    if (c.id === chat.id) newChat();
  } catch (e) {
    toast(explain(e));
  }
  refreshChats();
}

// ------------------------------------------------------------------ open chat
function greeting() {
  const hour = new Date().getHours();
  if (hour < 5) return "İyi geceler";
  if (hour < 12) return "Günaydın";
  return hour < 18 ? "İyi günler" : "İyi akşamlar";
}

function newChat() {
  opening++;
  chat = { id: null, used: null };
  $("title").textContent = "Yeni sohbet";
  const empty = el("div", "empty");
  const ideas = el("div", "ideas");
  IDEAS.forEach((idea, i) => {
    const button = el("button");
    button.type = "button";
    button.dataset.kind = idea.mode ?? "";
    if (idea.draws) button.dataset.draws = "";
    if (idea.edits) button.dataset.edits = "";
    button.style.setProperty("--n", i);
    button.append(icon(idea.icon), idea.label);
    button.addEventListener("click", () => start(idea));
    ideas.append(button);
  });
  empty.append(el("div", "mark"), el("h2", "", greeting()), ideas);
  move(() => {
    $("log").replaceChildren(empty);
    afterSwitch();
    toBottom();
  });
  $("text").focus();
}

function start(idea) {
  const box = document.querySelector(`[name="mode"][value="${idea.mode}"]`);
  if (box?.disabled) return toast("Bu özellik şu an kullanılamıyor.");
  if (box) choose(box, true);
  $("text").value = idea.text;
  grow();
  $("text").focus();
  if (idea.pick) $("picker").click();
}

async function openChat(id) {
  const mine = ++opening;
  let c;
  try {
    c = await call(`/api/chats/${id}`);
    if (mine !== opening) return;
  } catch (e) {
    if (mine !== opening) return;
    toast(explain(e));
    return refreshChats();
  }
  chat = { id: c.id, used: c.used };
  $("title").textContent = c.title;
  // the old answer is kept in the file until the new one is there
  if (live?.id === id && live.again) while (c.messages.at(-1)?.role === "assistant") c.messages.pop();
  const redrawn = live?.id === id && live.redraw;
  const views = c.messages.map((m) => (m.role === "user" ? userView(m) :
    redrawn && m.steps.some((s) => s.picture === redrawn) ? live.view.node : botView(m, c.used).node));
  move(() => {
    if (chat.id !== id) return;                      // another chat was opened meanwhile
    $("log").replaceChildren(...views);
    if (live?.id === id && !live.redraw) $("log").append(live.view.node);
    afterSwitch();
    toBottom(true);
  });
}

function closeMenu() {
  document.body.classList.remove("menu");
  $("menu").setAttribute("aria-expanded", "false");
}

function afterSwitch() {
  closeMenu();
  stopEdit();
  showMode();
  showChats();
  markLast();
}

// Only the last answer can be written again and only the last question changed. The logo sits beside the last answer.
function markLast() {
  const pens = [...$("log").querySelectorAll("[data-edit]")];
  pens.forEach((b, i) => { b.hidden = i !== pens.length - 1 || Boolean(live); });
  const all = [...$("log").querySelectorAll(".bot")];
  all.forEach((b, i) => { b.querySelector("[data-again]").hidden = i !== all.length - 1 || Boolean(live); });
  for (const b of $("log").querySelectorAll("[data-more]")) b.hidden = !b.dataset.more || b.closest(".bot") !== all.at(-1) || Boolean(live);
  for (const b of $("log").querySelectorAll(".redraw :is(button, select)")) b.disabled = Boolean(live);
  const place = (all.at(-1) ?? $("log")).querySelector(".mark");
  if (place && logo.parentElement !== place) {
    logo.removeAttribute("style");
    place.append(logo);
  }
  mood();
}

function userView(m) {
  const node = el("div", "user");
  const pictures = (m.attachments ?? []).filter((a) => a.kind === "image");
  if (pictures.length) {
    const row = el("div", "pics");
    for (const p of pictures) {
      const img = el("img");
      img.alt = p.name;
      img.addEventListener("load", () => toBottom());
      img.src = `/pictures/${p.file}`;
      row.append(img);
    }
    node.append(row);
  }
  for (const a of m.attachments ?? []) if (a.kind === "text") node.append(el("span", "doc", a.name));
  node.append(m.text ?? "");
  const pen = el("button", "round");
  pen.append(icon("pen"));
  pen.type = "button";
  pen.title = "Düzenle";
  pen.setAttribute("aria-label", "Mesajı düzenle");
  pen.dataset.edit = "";
  pen.addEventListener("click", () => startEdit(m));
  node.append(pen);
  return node;
}

function botView(m, used) {
  const node = el("article", "bot");
  const thinking = el("details");
  const summary = el("summary", "", "Nasıl düşündü");
  const thoughts = el("div");
  thinking.append(summary, thoughts);
  const more = el("button", "quiet more");
  more.type = "button";
  more.hidden = true;
  more.addEventListener("click", () => {
    steps.classList.remove("folded");
    more.hidden = true;
  });
  const steps = el("ul", m ? "steps folded" : "steps folded live");
  steps.dataset.kind = used ?? "";
  const drawn = el("div", "drawings");
  const body = el("div", "md");
  const wait = el("p", "wait");
  const notes = el("div");
  const acts = el("div", "acts");
  const copy = el("button", "quiet", "Kopyala");
  copy.type = "button";
  copy.dataset.copy = "answer";
  const again = el("button", "quiet", "Yeniden yaz");
  again.type = "button";
  again.dataset.again = "";
  const goOn = el("button", "quiet", "Devam et");     // for an answer that was cut off
  goOn.type = "button";
  goOn.hidden = true;
  goOn.dataset.more = "";
  acts.append(copy, again, goOn);
  const main = el("div", "body");
  main.append(thinking, more, steps, drawn, body, wait, notes, acts);
  node.append(el("div", "mark"), main);
  let written;                                       // which words are new: they fade in

  const view = {
    node, text: "", thought: "", phase: "think", accepted: false,
    addStep(s) {
      const row = el("li");
      row.append(s.ok === undefined ? el("span", "ring") : icon(s.ok ? "tick" : "cross"));
      row.append(el("b", "", s.label), el("span", "", [s.site, s.detail].filter(Boolean).join(": ")));
      row.title = s.detail;
      steps.append(row);
      steps.hidden = false;
      const folded = steps.classList.contains("folded") ? steps.children.length - 5 : 0;
      more.hidden = folded < 1;
      if (folded > 0) more.textContent = `Önceki ${folded} adımı göster`;
      if (s.picture) view.draw(s.picture, s.detail, s.source);
      if (s.ok === false) view.stepDone(steps.children.length - 1, false);
    },
    draw(file, about, source) {                      // a picture that the model has drawn, or changed: then source is the old one
      const img = el("img");
      img.alt = about;
      img.addEventListener("load", () => toBottom());
      img.src = `/pictures/${file}`;
      const keep = el("a", "quiet", "Resmi kaydet");
      keep.href = img.src;
      keep.download = `${about.replace(/[\\/:*?"<>|.\s]+/g, " ").trim().slice(0, 60) || "resim"}.jpg`;
      const shape = el("select");
      shape.setAttribute("aria-label", "Resmin şekli");
      for (const [value, name] of source ? [["same", "Aynı şekil"], ...SHAPES] : SHAPES) shape.append(new Option(name, value));
      if (!source) img.addEventListener("load", () => {
        shape.value = img.naturalWidth > img.naturalHeight ? "wide" : img.naturalWidth < img.naturalHeight ? "tall" : "square";
      }, { once: true });
      const anew = el("button", "quiet", source ? "Yeniden düzenle" : "Yeniden çiz");
      anew.type = "button";
      anew.addEventListener("click", () => redraw(view, file, shape.value));
      const redo = el("span", "redraw");
      redo.append(anew, shape);
      anew.disabled = shape.disabled = Boolean(live);
      const under = el("figcaption");
      under.append(redo, keep);
      const frame = el("figure");
      frame.append(img, under);
      drawn.append(frame);
    },
    stepDone(i, ok, picture, source) {
      const row = steps.children[i];
      if (!row) return;
      if (picture) view.draw(picture, row.title, source);
      row.firstChild.replaceWith(icon(ok ? "tick" : "cross", "drawn"));
      row.classList.toggle("failed", !ok);
      if (!ok) row.append(el("span", "bad", "olmadı"));
    },
    note: (text, cls = "note") => notes.append(el("p", cls, text)),
    wait(text) {
      wait.hidden = !text;
      wait.textContent = text ?? "";
    },
    paint(done) {
      thinking.hidden = !view.thought;
      const chosen = view.level && $("think").querySelector(`[value="${view.level}"]`)?.label;
      summary.textContent = chosen ? `Nasıl düşündü (Otomatik: ${chosen})` : "Nasıl düşündü";
      thoughts.textContent = view.thought;
      render(body, view.text, done);
      if (!m && !calm.matches) written = freshen(body, written);
      copy.hidden = !view.text;
      node.copyText = view.text;
    },
    finish(r) {
      view.wait(null);
      for (const ring of steps.querySelectorAll(".ring")) ring.replaceWith(icon("cross"));      // cut off in the middle
      view.paint(true);
      if (r.stopped) view.note("Durduruldu.");
      if (r.cut) view.note("Cevap en uzun sınıra ulaştı.");
      goOn.dataset.more = view.text && (r.cut || r.stopped) ? "yes" : "";
      acts.hidden = false;
    },
  };
  steps.hidden = true;
  thinking.hidden = true;
  if (m) {
    view.text = m.text;
    view.thought = m.thinking;
    view.level = m.level;
    for (const s of m.steps) view.addStep(s);
    view.finish(m);
    if (m.error) view.note(m.error, "error");
  } else {
    acts.hidden = true;
  }
  return view;
}

// The question goes back into the message box; what was there returns afterwards.
function startEdit(m) {
  if (live) return;
  const count = m.attachments?.length ?? 0;
  editing = { files: count, before: editing ? editing.before : $("text").value };
  $("editing").firstChild.textContent = `Son mesajını değiştiriyorsun, cevap yeniden yazılacak.${count ? " Ekli dosyalar kalır." : ""}`;
  $("editing").hidden = false;
  $("text").value = m.text ?? "";
  grow();
  $("text").focus();
}

function stopEdit() {
  if (!editing) return;
  $("text").value = editing.before;
  editing = null;
  $("editing").hidden = true;
  draft();
}

async function saveChat() {
  try {
    const c = await call(`/api/chats/${chat.id}`);
    const parts = c.messages.map((m) => {
      const names = (m.attachments ?? []).map((a) => `[${a.name}]`);
      return `## ${m.role === "user" ? "Sen" : "Kandil"}\n\n${[...names, m.text || m.error || ""].join("\n")}\n`;
    });
    const link = el("a");
    link.href = URL.createObjectURL(new Blob([`# ${c.title}\n\n${parts.join("\n")}`], { type: "text/markdown" }));
    link.download = `${c.title.replace(/[\\/:*?"<>|.]+/g, " ").trim() || "sohbet"}.md`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
    toast("Sohbet İndirilenler klasörüne kaydedildi.");
  } catch (e) {
    toast(explain(e));
  }
}

let stick = true;
let bottom = 0;                        // where toBottom left the page
const above = () => $("scroll").scrollHeight - $("scroll").scrollTop - $("scroll").clientHeight;
$("scroll").addEventListener("scroll", () => {
  stick = above() < 60;
  $("down").hidden = stick;
});
function toBottom(force) {
  const s = $("scroll");
  // new text can come before the browser tells about a scroll: moving up by hand must win
  if (force) stick = true;
  else if (stick && s.scrollTop < bottom - 60 && above() >= 60) stick = false;
  if (!stick) return;
  s.scrollTop = s.scrollHeight;
  bottom = s.scrollTop;
}

// ------------------------------------------------------------------ asking
const switches = [...document.querySelectorAll('[name="mode"]')];

function mode() {
  return switches.filter((box) => box.checked).map((box) => box.value).join(" ") || "off";
}

// The switches stay as the user left them, also in the next chat and after a restart.
const wanted = new Set((localStorage.getItem("reach") ?? "").split(" ").filter(Boolean));
function choose(box, on) {
  if (on) wanted.add(box.value);
  else wanted.delete(box.value);
  localStorage.setItem("reach", [...wanted].join(" "));
  showMode();
}

// One line under the message box: what the switches allow now.
function reachText() {
  const on = mode().split(" ");
  if (on.some((m) => missing.includes(m))) return "Önce günlük kullandığın Chrome'a 'Playwright Extension' eklentisini kur.";
  const read = !on.includes("files") && mode() !== "off" && chat.used?.split(" ").includes("files");      // folder texts are in this chat
  const more = read ? " Bu sohbette okunan dosyalar da dışarı çıkabilir." : "";
  if (REACH[mode()]) return REACH[mode()] + more;
  return `Model hepsini birlikte kullanabilir. Kötü niyetli bir sayfa onu kandırabilir.${on.includes("computer") ? " Durdurmak için Esc'e bas." : ""}${more}`;
}

function showMode() {
  for (const box of switches) {
    box.disabled = !modes.includes(box.value);
    box.checked = !box.disabled && wanted.has(box.value);
  }
  const text = reachText();
  if ($("reach").textContent !== text) $("reach").replaceChildren(el("span", "", text));
  light();
}

function showBusy() {
  $("send").hidden = Boolean(live);
  $("stop").hidden = !live;
  markLast();
}

// again: write the last answer once more. say: a text from a button; the message box keeps what is in it.
async function send(again, say) {
  if (live) return toast("Başka bir cevap yazılıyor. Bitmesini bekle veya durdur.");
  if (again || say) stopEdit();
  const text = say ?? $("text").value.trim();
  const edit = Boolean(editing);
  if (!again && !text && !files.length && !editing?.files) return;
  const body = { chat: chat.id, mode: mode(), think: $("think").value, ...(again ? { again: true } : { text, files: say ? [] : files, edit }) };
  const view = botView(null, mode() === "off" ? chat.used : mode());
  live = { id: chat.id, view, again };
  showBusy();
  try {
    const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error ?? "Mesaj gönderilemedi. Tekrar dene.");
    if (!again && !say) {
      $("text").value = "";
      stopEdit();
      files = [];
      showFiles();
      draft();
    }
    await follow(r, view, again, edit);
  } catch (e) {
    if (view.accepted) {
      view.finish({});
      view.note(explain(e), "error");
    } else {
      toast(explain(e));          // nothing was accepted: the message stays in the box
    }
  } finally {
    const { id } = live;
    live = null;
    showBusy();
    if (view.kept && chat.id === id) openChat(id);
    if (document.hidden) document.title = `${view.whole ? "Cevap hazır" : "Cevap yarım kaldı"} - Kandil`;
    refreshChats();
    if (!document.querySelector("dialog[open]") && document.activeElement === document.body) $("text").focus();
  }
}

// The same picture with other chance, and in another shape if wanted. The old one stays.
async function redraw(view, picture, shape) {
  if (live) return toast("Başka bir cevap yazılıyor. Bitmesini bekle veya durdur.");
  live = { id: chat.id, view, redraw: picture };
  view.phase = "work";
  showBusy();
  view.wait("Çizim modeli açılıyor");
  view.node.querySelector(".wait").scrollIntoView({ block: "nearest" });
  let ended = false;
  try {
    const r = await fetch("/api/redraw", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ chat: chat.id, picture, shape }) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error ?? "Resim çizilemedi. Tekrar dene.");
    await events(r, (e) => {
      if (e.t === "progress") view.wait(e.text);
      else if (e.t === "drawn") {
        view.addStep(e.step);
        const img = view.node.querySelector("figure:last-child img");
        img.addEventListener("load", () => img.scrollIntoView({ block: "nearest" }));
      } else if (e.t === "error") toast(e.message);
      else if (e.t === "end") ended = true;
    });
    if (!ended) throw new Error("Çizim yarıda kesildi. Tekrar dene.");
  } catch (e) {
    toast(explain(e));
  } finally {
    const { id } = live;
    live = null;
    view.wait(null);
    showBusy();
    if (chat.id === id && !view.node.isConnected) openChat(id);      // another chat was open meanwhile
    refreshChats();
  }
}

// Calls handle with each event of an answer, as they come.
async function events(response, handle) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const line of lines) if (line) handle(JSON.parse(line));
  }
}

async function follow(response, view, again, edit) {
  let timer = null;
  let cost = 0;
  const paint = () => {
    timer = null;
    const began = performance.now();
    view.paint(false);
    cost = performance.now() - began;
    toBottom();
  };
  const later = () => { timer ??= setTimeout(paint, Math.max(60, cost * 4)); };
  const flush = () => {
    clearTimeout(timer);
    timer = null;
  };
  const phase = (name) => {
    view.phase = name;
    mood();
  };
  let ended = false;
  let failed;
  const handle = (e) => {
    if (e.t === "chat") {
      view.accepted = true;
      const here = chat.id === live.id;
      live.id = e.id;
      if (here) {
        chat = { id: e.id, used: e.used };
        $("title").textContent = e.title;
        showMode();
        move(() => {
          if (chat.id !== e.id) return;              // another chat was opened meanwhile
          $("log").querySelector(".empty")?.remove();
          if (again) while ($("log").lastElementChild?.classList.contains("bot")) $("log").lastElementChild.remove();
          else {
            if (edit) {
              while ($("log").lastElementChild?.classList.contains("bot")) $("log").lastElementChild.remove();
              $("log").lastElementChild?.remove();
            }
            const mine = userView(e.message);
            mine.classList.add("in");
            $("log").append(mine);
          }
          $("log").append(view.node);
          markLast();
          toBottom(true);
        });
      }
      refreshChats();
    } else if (e.t === "status") {
      phase("open");
      view.wait(e.text);
    }
    else if (e.t === "note") view.note(e.text);
    else if (e.t === "level") view.level = e.d;
    else if (e.t === "think") {
      view.thought += e.d;
      view.wait("Düşünüyor");
      phase("think");
      later();
    } else if (e.t === "text") {
      view.text += e.d;
      view.wait(null);
      phase("write");
      later();
    } else if (e.t === "tool") {
      view.addStep(e.step);
      view.wait(e.wait ?? "Çalışıyor");
      phase("work");
      toBottom();
    } else if (e.t === "progress") view.wait(e.text);
    else if (e.t === "tool_done") {
      view.stepDone(e.id, e.ok, e.picture, e.source);
      view.wait("Okuyor");
      phase("think");
    } else if (e.t === "error") {
      flush();
      ended = true;
      failed = e.message;
      view.finish({});
      view.note(failed, "error");
    } else if (e.t === "end" && e.kept) {
      flush();
      ended = view.kept = true;
      toast(`${failed ?? "Durduruldu."} Eski cevap yerinde duruyor.`);
    } else if (e.t === "end" && !ended) {
      flush();
      ended = true;
      view.finish(e);
      view.whole = !e.stopped;
      if (e.stats?.tok_s) $("speed").textContent = `Son cevap: saniyede ${Math.round(e.stats.tok_s)} kelime parçası`;
    }
    toBottom();
  };
  try {
    await events(response, handle);
  } finally {
    flush();
  }
  if (!ended) throw new Error("Cevap yarıda kesildi. \"Yeniden yaz\" ile tekrar dene.");
}

// ------------------------------------------------------------------ connected tools
const MODES = { internet: "İnternet", files: "Klasör", chrome: "Chrome", computer: "Windows" };
let checked = null;                    // the result of the last real try

function showLinks(groups, busy) {
  $("links-list").replaceChildren(...groups.map((g) => {
    const part = el("section");
    part.dataset.kind = g.mode;
    part.append(el("h3", "", MODES[g.mode]));
    const list = el("ul");
    for (const s of g.servers) {
      const row = el("li");
      row.dataset.state = busy ? "busy" : s.state;
      const words = el("div");
      words.append(el("b", "", s.title), el("span", "", s.about));
      const state = { ready: `Çalışıyor, ${s.tools} araç`, failed: "Bağlanamadı", off: "Kapalı", missing: "Eklenti kurulu değil" }[s.state];
      row.append(el("i", busy ? "ring" : "dot"), words, el("em", "", busy ? "Deneniyor" : state));
      list.append(row);
    }
    part.append(list);
    return part;
  }));
}

async function readLinks() {
  const groups = await call("/api/tools");
  for (const g of groups) {            // closed again after a try: the try still says that it works
    for (const [i, s] of g.servers.entries()) {
      const tried = checked?.find((c) => c.mode === g.mode)?.servers[i];
      if (s.state === "off" && tried) g.servers[i] = tried;
    }
  }
  return groups;
}

async function checkLinks() {
  $("links-check").disabled = true;
  try {
    showLinks(await call("/api/tools"), true);
    checked = await call("/api/tools", {});
    showLinks(checked);
  } catch (e) {
    showLinks(await readLinks().catch(() => []));
    toast(explain(e));
  } finally {
    $("links-check").disabled = false;
  }
}

$("links-open").addEventListener("click", async () => {
  try {
    if (!$("links-check").disabled) showLinks(await readLinks());
    $("links").showModal();
  } catch (e) {
    toast(explain(e));
  }
});
$("links-check").addEventListener("click", checkLinks);
$("links-close").addEventListener("click", () => $("links").close());
$("links").addEventListener("click", (e) => { if (e.target === $("links")) $("links").close(); });

// ------------------------------------------------------------------ wishes for every chat
$("wishes-open").addEventListener("click", async () => {
  try {
    $("wishes-text").value = (await call("/api/note")).text;
    $("wishes").showModal();
  } catch (e) {
    toast(explain(e));
  }
});
$("wishes-save").addEventListener("click", async () => {
  try {
    await call("/api/note", { text: $("wishes-text").value });
    $("wishes").close();
    toast("Kaydedildi. Bundan sonraki cevaplarda geçerli.");
  } catch (e) {
    toast(explain(e));
  }
});
$("wishes-close").addEventListener("click", () => $("wishes").close());

// ------------------------------------------------------------------ files
async function addFiles(list) {
  for (const f of list) {
    if (files.length >= 8) {
      toast("En fazla 8 dosya eklenebilir.");
      break;
    }
    if (f.size > MAX_FILE) {
      toast(`${f.name} çok büyük. En fazla 25 MB eklenebilir.`);
      continue;
    }
    try {
      const url = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(f);
      });
      files.push({ name: f.name, data: url.slice(url.indexOf(",") + 1) });
    } catch {
      toast(`${f.name} okunamadı. Klasör eklenemez, dosyaları tek tek seç.`);
    }
  }
  showFiles();
}

// Files of an unsent message are still there after a restart. They are too big for localStorage.
function shelf(kind, work) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("taslak", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("dosyalar");
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const t = open.result.transaction("dosyalar", kind);
      const r = work(t.objectStore("dosyalar"));
      t.oncomplete = () => { open.result.close(); resolve(r.result); };
      t.onabort = () => { open.result.close(); reject(t.error); };
    };
  });
}
let shelved = shelf("readonly", (s) => s.get("ekli")).then((old) => {
  if (!old?.length) return;
  files = [...old, ...files].slice(0, 8);
  listFiles();
}).catch(() => {});                    // without it the files are only not remembered
function showFiles() {
  listFiles();
  shelved = shelved.then(() => shelf("readwrite", (s) => s.put(files, "ekli"))).catch(() => {});
}

function listFiles() {
  $("files").replaceChildren(...files.map((f) => {
    const li = el("li");
    const remove = el("button", "quiet", "Çıkar");
    remove.type = "button";
    remove.setAttribute("aria-label", `${f.name} dosyasını çıkar`);
    remove.addEventListener("click", () => {
      files = files.filter((x) => x !== f);
      showFiles();
    });
    li.append(el("span", "", f.name), remove);
    return li;
  }));
}

function grow() {
  const t = $("text");
  t.style.height = "auto";
  t.style.height = `${t.scrollHeight}px`;
  // rounding at 125 % screen scale left a scrollbar on an empty box: show one only when the box is really full
  t.style.overflowY = t.scrollHeight > t.clientHeight + 2 ? "auto" : "hidden";
}
window.addEventListener("resize", grow);

// An unsent message is still there after a restart.
function draft() {
  localStorage.setItem("draft", editing ? editing.before : $("text").value);
  grow();
}

// ------------------------------------------------------------------ events
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  send(false);
});
$("text").addEventListener("input", draft);
$("edit-cancel").addEventListener("click", stopEdit);
$("save").addEventListener("click", saveChat);
$("text").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    send(false);
  }
});
$("text").addEventListener("paste", (e) => {
  if (e.clipboardData.files.length) {
    e.preventDefault();
    addFiles([...e.clipboardData.files]);
  }
});
$("stop").addEventListener("click", () => call("/api/stop", {}).catch((e) => toast(explain(e))));
$("new").addEventListener("click", newChat);
$("find").addEventListener("input", search);
const level = localStorage.getItem("think") ?? "auto";
$("think").value = level === "deep" ? "max" : level;                      // the name in an older version
if (!$("think").value) $("think").value = "auto";
$("think").addEventListener("change", () => localStorage.setItem("think", $("think").value));
$("modes").addEventListener("change", (e) => choose(e.target, e.target.checked));
$("down").addEventListener("click", () => $("scroll").scrollTo({ top: $("scroll").scrollHeight, behavior: calm.matches ? "auto" : "smooth" }));
$("attach").addEventListener("click", () => $("picker").click());
$("picker").addEventListener("change", async () => {
  await addFiles([...$("picker").files]);
  $("picker").value = "";
});
$("menu").addEventListener("click", () => {
  $("menu").setAttribute("aria-expanded", String(document.body.classList.toggle("menu")));
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !document.querySelector("dialog[open], select:open")) {
    if (document.body.classList.contains("menu")) closeMenu();
    else if (live && live.id === chat.id) $("stop").click();
    else stopEdit();
  }
  if (e.ctrlKey && e.shiftKey && e.code === "KeyO" && !document.querySelector("dialog[open]")) {
    e.preventDefault();
    newChat();
  }
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) document.title = "Kandil"; });
document.addEventListener("click", (e) => {
  if (document.body.classList.contains("menu") && !e.target.closest("#side, #menu")) closeMenu();
});

for (const type of ["dragover", "dragleave", "drop"]) {
  document.addEventListener(type, (e) => {
    e.preventDefault();
    $("composer").classList.toggle("drop", type === "dragover");
    if (type === "drop" && e.dataTransfer.files.length) addFiles([...e.dataTransfer.files]);
  });
}

$("log").addEventListener("click", async (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  if (button.dataset.again !== undefined) return send(true);
  if (button.dataset.more) return send(false, "devam et");
  if (!button.dataset.copy) return;
  const text = button.dataset.copy === "code" ? button.closest(".code").querySelector("code").textContent : button.closest(".bot").copyText;
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = "Kopyalandı";
  } catch {
    button.textContent = "Kopyalanamadı";
  }
  setTimeout(() => { button.textContent = "Kopyala"; }, 1500);
});

function showTheme() {
  const dark = document.documentElement.dataset.theme === "dark";
  $("theme").replaceChildren(icon(dark ? "sun" : "moon"));
  $("theme").title = dark ? "Açık temaya geç" : "Koyu temaya geç";
  $("theme").setAttribute("aria-label", $("theme").title);
  light();
}
$("theme").addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  const r = $("theme").getBoundingClientRect();
  document.documentElement.style.setProperty("--x", `${r.left + r.width / 2}px`);
  document.documentElement.style.setProperty("--y", `${r.top + r.height / 2}px`);
  localStorage.setItem("theme", next);
  move(() => {
    document.documentElement.dataset.theme = next;
    showTheme();
  }, "lighting");
});

setTimeout(() => document.body.classList.remove("first"), 2200);
showTheme();
$("text").value = localStorage.getItem("draft") ?? "";
newChat();
grow();
refreshState();
refreshChats();
call("/api/tools").then((g) => { $("links-count").textContent = g.reduce((n, x) => n + x.servers.length, 0); }, () => {});
