// Model text to safe page content. Everything passes DOMPurify; formulas and code colours are added after that.
/* global marked, DOMPurify, hljs, katex */

const escape = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const math = (tex, block) => `<${block ? "div" : "span"} data-math="${block ? "block" : "inline"}">${escape(tex)}</${block ? "div" : "span"}>`;

const rule = (name, level, hint, pattern, block) => ({
  name,
  level,
  start: (src) => src.match(hint)?.index,
  tokenizer(src) {
    const m = pattern.exec(src);
    return m ? { type: name, raw: m[0], tex: (m[1] ?? m[2]).trim() } : undefined;
  },
  renderer: (t) => math(t.tex, block),
});

marked.use({
  gfm: true,
  breaks: true,
  extensions: [
    rule("mathBlock", "block", /\$\$|\\\[/, /^(?:\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\])(?:\n|$)/, true),
    rule("mathWide", "inline", /\$\$|\\\[/, /^(?:\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\])/, true),
    // "$5 ile $10" is money: a formula has no space inside the signs and no digit after the last one
    rule("mathInline", "inline", /\$|\\\(/, /^(?:\$(?![\s$])((?:\\.|[^\\$\n])+?)(?<!\s)\$(?!\d)|\\\(([\s\S]+?)\\\))/, false),
  ],
});

DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "A") {
    if (!/^(https?:|mailto:)/i.test(node.getAttribute("href") ?? "")) node.removeAttribute("href");
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});

const CLEAN = {
  ALLOWED_TAGS: ["a", "b", "blockquote", "br", "code", "del", "div", "em", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "input",
    "kbd", "li", "ol", "p", "pre", "s", "span", "strong", "sub", "sup", "table", "tbody", "td", "th", "thead", "tr", "u", "ul"],
  ALLOWED_ATTR: ["href", "class", "start", "type", "checked", "disabled", "align", "data-math", "target", "rel"],
  ALLOW_DATA_ATTR: false,
  RETURN_DOM_FRAGMENT: true,
};

// While an answer is still being written, formulas and code colours wait: half a formula is only an error message.
export function render(target, text, done) {
  const page = DOMPurify.sanitize(marked.parse(text), CLEAN);
  for (const box of page.querySelectorAll("input")) {
    if (box.type === "checkbox") box.disabled = true;
    else box.remove();
  }
  for (const table of page.querySelectorAll("table")) {
    const wide = document.createElement("div");
    wide.className = "wide";
    table.replaceWith(wide);
    wide.append(table);
  }
  for (const code of page.querySelectorAll("pre > code")) codeBox(code, done);
  for (const node of page.querySelectorAll("[data-math]")) {
    try {
      katex.render(node.textContent, node, { displayMode: node.dataset.math === "block", throwOnError: !done, trust: false, maxExpand: 200 });
    } catch {
      // not finished yet: the plain text stays until the rest arrives
    }
  }
  target.replaceChildren(page);
}

// Lets the newest words fade in. The page is drawn again for every piece of text, so each word is told how old it is.
// old: what the call before returned.
export function freshen(target, old = { length: 0, pieces: [] }) {
  const now = performance.now();
  const length = target.textContent.length;
  const pieces = old.pieces.filter((p) => now - p.time < 500);
  if (length > old.length) pieces.push({ from: old.length, time: now });
  const words = document.createTreeWalker(target, NodeFilter.SHOW_TEXT);
  let node = words.lastChild();
  let end = length;
  let i = pieces.length - 1;
  while (node && i >= 0) {                           // from the last word backwards
    const before = words.previousNode();
    const begin = end - node.data.length;
    const plain = node.data.trim() && !node.parentElement.closest(".code, .katex");
    while (i >= 0 && end > begin) {
      const from = Math.max(pieces[i].from, begin);
      if (from < end && plain) {
        const span = document.createElement("span");
        span.className = "fresh";
        span.style.animationDelay = `${Math.round(pieces[i].time - now)}ms`;
        const word = node.splitText(from - begin);
        word.replaceWith(span);
        span.append(word);
      }
      end = Math.min(end, from);
      if (pieces[i].from < begin) break;             // this piece began in the text before
      i -= 1;
    }
    end = begin;
    node = before;
  }
  return { length, pieces };
}

function codeBox(code, done) {
  const language = /language-([\w+#-]+)/.exec(code.className)?.[1] ?? "";
  if (done && language && hljs.getLanguage(language)) {
    code.innerHTML = hljs.highlight(code.textContent, { language, ignoreIllegals: true }).value;
  }
  const box = document.createElement("div");
  box.className = "code";
  const bar = document.createElement("div");
  const name = document.createElement("span");
  name.textContent = language || "kod";
  const copy = document.createElement("button");
  copy.type = "button";
  copy.className = "quiet";
  copy.dataset.copy = "code";
  copy.textContent = "Kopyala";
  bar.append(name, copy);
  const pre = code.parentElement;
  pre.replaceWith(box);
  pre.tabIndex = 0;
  box.append(bar, pre);
}
