import { mkdirSync, readFileSync, rmSync } from "node:fs";
import { expect, test } from "@playwright/test";

const address = () => JSON.parse(readFileSync(`${process.env.E2E_DATA}/acik.json`, "utf8")).url;
let errors;

test.beforeEach(async ({ page }) => {
  errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(address());
  await expect(page.locator("#state-text")).toHaveText(/^Hazır/);
});
test.afterEach(() => { expect(errors.filter((e) => !/status of 4\d\d/.test(e))).toEqual([]); });

const send = async (page, text) => {
  await page.getByRole("textbox", { name: "Mesaj" }).fill(text);
  await page.keyboard.press("Enter");
};
const last = (page) => page.locator(".bot").last();
const done = (page) => expect(page.locator("#send")).toBeVisible();

test("asks, continues, reopens, renames and deletes a chat", async ({ page }) => {
  await expect(page.getByRole("heading", { name: /^(İyi|Günaydın)/ })).toBeVisible();
  await send(page, "birinci soru");
  await expect(last(page)).toContainText("Cevap: birinci soru (2 mesaj)");
  await send(page, "ikinci");
  await expect(last(page)).toContainText("ikinci (4 mesaj)");
  await done(page);
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await expect(page.locator(".bot")).toHaveCount(0);
  await page.locator(".chat .open", { hasText: "birinci soru" }).first().click();
  await expect(page.locator(".bot")).toHaveCount(2);

  const row = page.locator(".chat.on");
  await row.hover();
  await row.getByRole("button", { name: "Adlandır" }).click();
  await page.locator("#ask-input").fill("Işık ödevi");
  await page.keyboard.press("Enter");
  await expect(page.locator("#title")).toHaveText("Işık ödevi");
  await page.getByRole("searchbox").fill("IŞIK");
  await expect(page.locator(".chat")).toHaveCount(1);

  await row.hover();
  await row.getByRole("button", { name: "Sil" }).click();
  await page.getByRole("button", { name: "Vazgeç" }).click();
  await expect(page.locator(".chat")).toHaveCount(1);
  await row.hover();
  await row.getByRole("button", { name: "Sil" }).click();
  await page.locator("#ask-yes").click();
  await expect(page.locator(".chat")).toHaveCount(0);
  await expect(page.locator(".bot")).toHaveCount(0);
});

test("shows tables, code, formulas and thinking; scripts in an answer do not run", async ({ page }) => {
  await send(page, "biçim");
  await done(page);
  const bot = last(page);
  await expect(bot.locator("h2")).toHaveText("Başlık");
  await expect(bot.locator("td").first()).toHaveText("Çay");
  await expect(bot.locator(".katex")).toHaveCount(1);
  await expect(bot).toContainText("$5 ile $10");
  await expect(bot.locator(".hljs-keyword").first()).toHaveText("def");
  await expect(bot.locator("img, script")).toHaveCount(0);
  await expect(bot.locator("a[href]")).toHaveCount(1);
  expect(await page.evaluate(() => window.hacked)).toBeUndefined();
  await bot.locator("summary").click();
  await expect(bot.locator("details > div")).toHaveText("Önce düşündüm.");
  await bot.locator('[data-copy="code"]').click();
  await expect(bot.locator('[data-copy="code"]')).toHaveText("Kopyalandı");
  expect((await page.evaluate(() => navigator.clipboard.readText())).replaceAll("\r", "")).toBe("def topla(a, b):\n    return a + b\n");
});

test("stops an answer, keeps the written part and writes it again", async ({ page }) => {
  await send(page, "yavaş");
  await expect(last(page)).toContainText("parça3");
  await page.getByRole("button", { name: "Durdur" }).click();
  await expect(last(page)).toContainText("Durduruldu.");
  await done(page);
  await page.getByRole("button", { name: "Yeniden yaz" }).click();
  await expect(last(page)).toContainText("parça3");
  await expect(page.locator(".bot")).toHaveCount(1);
  await page.getByRole("button", { name: "Durdur" }).click();
  await done(page);
  await page.reload();
  await page.locator(".chat .open", { hasText: "yavaş" }).first().click();
  await expect(last(page)).toContainText("Durduruldu.");
});

test("another chat can be read while an answer is being written", async ({ page }) => {
  await send(page, "eski sohbet");
  await done(page);
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await send(page, "yavaş");
  await expect(last(page)).toContainText("parça2");
  await page.locator(".chat .open", { hasText: "eski sohbet" }).first().click();
  await expect(page.locator(".bot")).toHaveCount(1);
  await expect(last(page)).not.toContainText("parça");
  await page.locator(".chat .open", { hasText: "yavaş" }).first().click();
  await expect(last(page)).toContainText("parça");
  await page.getByRole("button", { name: "Durdur" }).click();
  await done(page);
});

test("internet is off at first, shows its sites and closes nothing else", async ({ page }) => {
  await expect(page.locator("#reach")).toHaveText("Yazdıkların bu bilgisayarda kalır.");
  await page.getByRole("switch", { name: "İnternet" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-reach", "internet");
  await send(page, "ara: hava durumu");
  await expect(last(page).locator(".steps li")).toContainText("Web'de arıyor");
  await expect(last(page).locator(".steps li")).toContainText("exa.ai: hava durumu");
  await expect(last(page)).toContainText("Araç dedi ki: sonuç");
  await done(page);
  await expect(page.locator('[name="mode"]:enabled')).toHaveCount(4);
  await page.getByRole("switch", { name: "İnternet" }).click();
  await expect(page.locator("#reach")).toHaveText("Yazdıkların bu bilgisayarda kalır.");
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await expect(page.locator('[name="mode"]:checked')).toHaveCount(0);
});

test("internet and folder work together in one chat", async ({ page }) => {
  await page.getByRole("switch", { name: "İnternet" }).click();
  await page.getByRole("switch", { name: "Klasör" }).click();
  await expect(page.locator('[name="mode"]:checked')).toHaveCount(2);
  await expect(page.locator("body")).toHaveAttribute("data-reach", "internet files");
  await expect(page.locator("#reach")).toContainText("O klasöre özel dosya koyma");
  await send(page, "ara: hava");
  await expect(last(page).locator(".steps li")).toContainText("Web'de arıyor");
  await done(page);
  await send(page, "dosya: not.txt");
  await expect(last(page).locator(".steps li")).toContainText("Dosyalara bakıyor");
  await done(page);
  await page.getByRole("switch", { name: "Klasör" }).click();
  await expect(page.locator("#reach")).toContainText("okunan dosyalar da dışarı çıkabilir");
});

test("all four permissions work together in one chat and stay on", async ({ page }) => {
  const extension = `${process.env.E2E_DATA}/eklenti`;
  const lamp = () => page.evaluate(() => getComputedStyle(document.body).getPropertyValue("--lamp"));
  mkdirSync(extension, { recursive: true });
  try {
    await page.reload();
    for (const name of ["Windows", "Chrome", "Klasör", "İnternet"]) {
      await page.getByRole("switch", { name }).focus();
      await page.keyboard.press("Space");
      await expect(page.getByRole("switch", { name })).toBeChecked();
    }
    await expect(page.locator('[name="mode"]:checked')).toHaveCount(4);
    await expect(page.locator("body")).toHaveAttribute("data-reach", "internet files chrome computer");
    await expect(page.locator("#reach")).toContainText("Kötü niyetli bir sayfa onu kandırabilir");
    await expect(page.locator("#reach")).toContainText("Durdurmak için Esc");
    await expect.poll(lamp).toBe(await page.evaluate(() => {
      const probe = document.createElement("i");
      probe.style.color = "var(--lamp-computer)";
      document.body.append(probe);
      const color = getComputedStyle(probe).color;
      probe.remove();
      return color;
    }));
    for (const [text, step] of [["ara: hava", "Web'de arıyor"], ["dosya: a.txt", "Dosyalara bakıyor"], ["krom: https://example.com/", "Sayfayı açıyor"],
      ["yap: ctrl+s", "Tuşa basıyor"]]) {
      await send(page, text);
      await expect(last(page).locator(".steps li")).toContainText(step);
      await expect(last(page)).toContainText("Araç dedi ki: sonuç");
      await done(page);
    }
    await expect(page.locator(".bot")).toHaveCount(4);
    await page.reload();
    await expect(page.locator('[name="mode"]:checked')).toHaveCount(4);
    await page.getByRole("switch", { name: "Klasör" }).click();
    await expect(page.locator('[name="mode"]:checked')).toHaveCount(3);
    await expect(page.locator("body")).toHaveAttribute("data-reach", "internet chrome computer");
  } finally {
    rmSync(extension, { recursive: true, force: true });
  }
});

test("the switches stay as they were left, in the next chat and after a restart", async ({ page }) => {
  const one = (name) => page.getByRole("switch", { name });
  await one("Windows").click();
  await page.locator("#think").selectOption("off");
  await page.reload();
  await expect(one("Windows")).toBeChecked();
  await expect(page.locator("body")).toHaveAttribute("data-reach", "computer");
  await expect(page.locator("#think")).toHaveValue("off");
  await one("İnternet").click();
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await expect(page.locator('[name="mode"]:checked')).toHaveCount(2);
  await one("Windows").click();
  await page.reload();
  await expect(one("İnternet")).toBeChecked();
  await expect(page.locator('[name="mode"]:checked')).toHaveCount(1);
});

test("a chat that used the internet can use Windows later", async ({ page }) => {
  const windows = page.getByRole("switch", { name: "Windows" });
  await page.getByRole("switch", { name: "İnternet" }).click();
  await send(page, "ara: kalıcı ayar");
  await expect(last(page)).toContainText("Araç dedi ki");
  await done(page);
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await windows.click();
  await page.locator("#chats").getByRole("button", { name: /kalıcı ayar/ }).first().click();
  await expect(windows).toBeEnabled();
  await expect(windows).toBeChecked();
  await send(page, "yap: ctrl+s");
  await expect(last(page).locator(".steps li")).toContainText("Tuşa basıyor");
  await done(page);
});

test("your own Chrome asks for its extension, then works", async ({ page }) => {
  const extension = `${process.env.E2E_DATA}/eklenti`;
  rmSync(extension, { recursive: true, force: true });
  try {
    await page.getByRole("switch", { name: "Chrome" }).click();
    await expect(page.locator("#reach")).toContainText("eklentisini kur");
    await send(page, "ara: https://example.com/");
    await expect(page.locator("#toast")).toContainText("Playwright Extension");
    await expect(page.getByRole("textbox", { name: "Mesaj" })).toHaveValue("ara: https://example.com/");
    mkdirSync(extension);
    await expect(page.locator("#reach")).toContainText("bütün sekmelerini");
    await page.locator("#send").click();
    await expect(last(page).locator(".steps li")).toContainText("Sayfayı açıyor");
    await expect(last(page).locator(".wait")).toContainText("Allow düğmesine bas");
    await expect(last(page)).toContainText("Araç dedi ki: sonuç");
    await done(page);
  } finally {
    rmSync(extension, { recursive: true, force: true });
  }
});

test("a badge explains each permission, for the mouse and for the keyboard", async ({ page }) => {
  const tips = page.getByRole("tooltip");
  await expect(tips).toHaveCount(0);
  await page.waitForFunction(() => {          // the message box slides into place when the page opens
    const box = document.querySelector("#composer");
    return !document.getAnimations().some((a) => a.effect?.target?.contains?.(box) && a.playState !== "finished" && a.effect.getComputedTiming().endTime !== Infinity);
  });
  for (const [name, words] of [["İnternet", "sayfa okur"], ["Klasör", "Kandil klasöründe"], ["Chrome", "bütün sekmelere"], ["Windows", "Esc hemen durdurur"]]) {
    await page.getByRole("switch", { name }).hover();
    await expect(tips).toHaveCount(1);
    await expect(tips).toContainText(words);
    await expect(page.getByRole("switch", { name })).toHaveAccessibleDescription(new RegExp(words));
  }
  await page.mouse.move(5, 5);
  await expect(tips).toHaveCount(0);
  await page.locator("#attach").focus();
  await page.keyboard.press("Tab");
  await expect(tips).toContainText("sayfa okur");
  await page.setViewportSize({ width: 480, height: 800 });
  await page.getByRole("switch", { name: "Windows" }).focus();
  const box = await tips.filter({ hasText: "Esc" }).boundingBox();
  expect(box.x >= 0 && box.x + box.width <= 480).toBe(true);
});

test("the thinking levels, each goes to the server; an older saved name still works", async ({ page }) => {
  expect(await page.locator("#think option").allTextContents()).toEqual(["Otomatik", "Kapalı", "Az", "Normal", "Çok"]);
  await expect(page.locator("#think")).toHaveValue("auto");
  for (const level of ["auto", "low", "max"]) {
    await page.locator("#think").selectOption(level);
    const asked = page.waitForRequest("**/api/ask");
    await send(page, "düzey");
    expect((await asked).postDataJSON().think).toBe(level);
    await done(page);
  }
  for (const [old, now] of [["normal", "normal"], ["deep", "max"], ["???", "auto"]]) {
    await page.evaluate((v) => localStorage.setItem("think", v), old);
    await page.reload();
    await expect(page.locator("#think")).toHaveValue(now);
  }
});

test("the automatic level shows what it chose, also after the chat is opened again", async ({ page }) => {
  await send(page, "biçim");
  await done(page);
  await expect(last(page).locator("summary")).toHaveText("Nasıl düşündü (Otomatik: Az)");
  await page.reload();
  await page.locator(".chat .open", { hasText: "biçim" }).first().click();
  await expect(last(page).locator("summary")).toHaveText("Nasıl düşündü (Otomatik: Az)");
  await page.locator("#think").selectOption("low");
  await send(page, "biçim");
  await done(page);
  await expect(last(page).locator("summary")).toHaveText("Nasıl düşündü");
});

test("a cut answer goes on with one click, and the message box keeps its text", async ({ page }) => {
  await send(page, "uzun");
  await done(page);
  await page.getByRole("textbox", { name: "Mesaj" }).fill("yarım mesaj");
  await page.getByRole("button", { name: "Devam et" }).click();
  await expect(last(page)).toContainText("Cevap: devam et (4 mesaj)");
  await done(page);
  await expect(page.getByRole("textbox", { name: "Mesaj" })).toHaveValue("yarım mesaj");
  await expect(page.getByRole("button", { name: "Devam et" })).toHaveCount(0);
});

test("Esc stops the answer, but first closes what is open", async ({ page }) => {
  await send(page, "yavaş");
  await expect(last(page)).toContainText("parça3");
  await page.locator("#think").click();
  await page.keyboard.press("Escape");
  await expect(page.locator("#stop")).toBeVisible();
  await page.locator("#wishes-open").click();
  await page.keyboard.press("Escape");
  await expect(page.locator("#wishes")).toBeHidden();
  await expect(page.locator("#stop")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(last(page)).toContainText("Durduruldu.");
  await expect(page.getByRole("button", { name: "Devam et" })).toBeVisible();
});

test("the last question can be changed, and changing can be given up", async ({ page }) => {
  await send(page, "değişmeyen");
  await done(page);
  await page.locator("#picker").setInputFiles({ name: "ek.txt", mimeType: "text/plain", buffer: Buffer.from("ek yazı") });
  await expect(page.locator("#files li")).toHaveCount(1);
  await send(page, "yanlıs soru");
  await done(page);
  const pen = page.getByRole("button", { name: "Mesajı düzenle" });
  const box = page.getByRole("textbox", { name: "Mesaj" });
  await expect(pen).toHaveCount(1);
  await box.fill("yarım kalan");
  await pen.click();
  await expect(box).toHaveValue("yanlıs soru");
  await expect(page.locator("#editing")).toContainText("Ekli dosyalar kalır");
  await page.locator("#edit-cancel").click();
  await expect(box).toHaveValue("yarım kalan");
  await pen.click();
  await send(page, "doğru soru");
  await expect(last(page)).toContainText("doğru soru");
  await done(page);
  await expect(page.locator(".user")).toHaveCount(2);
  await expect(page.locator(".user").last()).toContainText("ek.txt");
  await expect(page.locator("#editing")).toBeHidden();
  await expect(box).toHaveValue("yarım kalan");
  await page.reload();
  await expect(box).toHaveValue("yarım kalan");
  await page.locator(".chat .open", { hasText: "değişmeyen" }).first().click();
  await expect(page.locator(".user")).toHaveCount(2);
  await expect(page.locator(".bot")).toHaveCount(2);
});

test("a new answer that fails or is stopped at once leaves the old one", async ({ page }) => {
  await send(page, "kalıcı cevap");
  await done(page);
  await page.route("**/api/ask", async (route) => {
    const id = await page.locator(".chat.on").count() && (await (await page.request.get(new URL("/api/chats", page.url()).href)).json())[0].id;
    const lines = [{ t: "chat", id, title: "kalıcı cevap", used: null }, { t: "error", message: "Modelle bağlantı koptu." }, { t: "end", kept: true }];
    await route.fulfill({ contentType: "application/x-ndjson", body: `${lines.map((l) => JSON.stringify(l)).join("\n")}\n` });
  });
  await page.getByRole("button", { name: "Yeniden yaz" }).click();
  await expect(page.locator("#toast")).toContainText("koptu. Eski cevap yerinde duruyor.");
  await expect(page.locator(".bot")).toHaveCount(1);
  await expect(last(page)).toContainText("Cevap: kalıcı cevap");
});

test("the chat clicked last is the one that opens", async ({ page }) => {
  for (const name of ["ağır sohbet", "hafif sohbet"]) {
    await page.getByRole("button", { name: "Yeni sohbet" }).click();
    await send(page, name);
    await done(page);
  }
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  let first = true;
  await page.route("**/api/chats/*", async (route) => {
    const slow = first;
    first = false;
    const r = await route.fetch();
    if (slow) await new Promise((go) => { setTimeout(go, 700); });
    await route.fulfill({ response: r });
  });
  await page.locator(".chat .open", { hasText: "ağır sohbet" }).first().click();
  await page.locator(".chat .open", { hasText: "hafif sohbet" }).first().click();
  await expect(page.locator("#title")).toHaveText("hafif sohbet");
  await page.waitForTimeout(1000);
  await expect(page.locator("#title")).toHaveText("hafif sohbet");
});

test("search finds words inside a chat, and a chat can be saved to a file", async ({ page }) => {
  const code = Date.now();                                        // chats of earlier runs may still be there
  await send(page, "Zürafa hakkında");
  await done(page);
  await send(page, `gizemli KILIÇ${code} balığı`);
  await done(page);
  await page.getByRole("searchbox").fill(`kılıç${code}`);
  await expect(page.locator(".chat")).toHaveCount(1);
  await expect(page.locator(".chat")).toContainText("Zürafa");
  await page.getByRole("searchbox").fill("olmayan kelime");
  await expect(page.locator("#chats")).toContainText("Bunu içeren sohbet yok.");
  const saving = page.waitForEvent("download");
  await page.getByRole("button", { name: "Sohbeti dosyaya kaydet" }).click();
  const file = await saving;
  expect(file.suggestedFilename()).toBe("Zürafa hakkında.md");
  const text = readFileSync(await file.path(), "utf8");
  expect(text).toContain(`## Sen\n\ngizemli KILIÇ${code} balığı`);
  expect(text).toContain("## Kandil\n\nCevap: gizemli");
});

test("wishes are kept for every chat, and the keyboard opens a new one", async ({ page }) => {
  const open = page.getByRole("button", { name: "Kalıcı isteklerin" });
  const box = page.getByRole("textbox", { name: "Kalıcı isteklerin" });
  await open.click();
  await box.fill("Kısa cevap ver.");
  await page.locator("#wishes-save").click();
  await expect(page.locator("#wishes")).toBeHidden();
  await page.reload();
  await open.click();
  await expect(box).toHaveValue("Kısa cevap ver.");
  await box.fill("");
  await page.locator("#wishes-save").click();
  await expect(page.locator("#wishes")).toBeHidden();
  await send(page, "selam");
  await done(page);
  await page.keyboard.press("Control+Shift+O");
  await expect(page.locator(".bot")).toHaveCount(0);
});

test("shows the connected tools and tries them", async ({ page }) => {
  const open = page.getByRole("button", { name: /^Bağlı MCP'ler/ });
  await expect(open).toContainText("4");
  await open.click();
  const list = page.getByRole("dialog", { name: "Bağlı MCP'ler" });
  await expect(list.getByRole("heading", { level: 3 })).toHaveText(["İnternet", "Klasör", "Chrome", "Windows"]);
  await list.getByRole("button", { name: "Hepsini dene" }).click();
  await expect(list.locator("li")).toHaveText([/Çalışıyor, 1 araç/, /Çalışıyor, 1 araç/, /Eklenti kurulu değil/, /Çalışıyor, 1 araç/]);
  await list.getByRole("button", { name: "Kapat" }).click();
  await expect(list).toBeHidden();
  await open.click();
  await expect(list.locator("li").first()).toContainText("Çalışıyor");
  await page.keyboard.press("Escape");
  await expect(list).toBeHidden();
});

test("uses the computer without asking, and Esc on the keyboard stops it", async ({ page }) => {
  await page.getByRole("button", { name: "Windows'ta bir iş yap" }).click();
  await expect(page.getByRole("switch", { name: "Windows" })).toBeChecked();
  await send(page, "yap: ctrl+s");
  await expect(last(page).locator(".steps li")).toContainText("Tuşa basıyorctrl+s");
  await expect(last(page)).toContainText("Araç dedi ki: sonuç");
  await done(page);
  await expect(last(page).locator(".steps .ring")).toHaveCount(0);
  await send(page, "yap: ESC");
  await expect(last(page)).toContainText("Durduruldu.");
  await done(page);
  await expect(page.locator(".bot")).toHaveCount(2);
});

test("the logo moves beside the answer, words settle, and the calm setting is respected", async ({ page }) => {
  await expect(page.locator(".empty .mark #logo")).toBeVisible();
  await send(page, "ilk");
  await expect(last(page).locator(".mark #logo")).toBeVisible();
  await expect(last(page).locator(".md")).toHaveText("Cevap: ilk (2 mesaj)");
  await done(page);
  await send(page, "ikinci");
  await expect(page.locator(".bot")).toHaveCount(2);
  await expect(last(page).locator(".mark #logo")).toBeVisible();
  await expect(page.locator("#logo")).toHaveCount(1);
  await expect(last(page).locator(".md")).toHaveText("Cevap: ikinci (4 mesaj)");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await expect(page.locator(".empty .mark #logo")).toBeVisible();
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
});

test("a long answer can be read from above while it is written", async ({ page }) => {
  await page.setViewportSize({ width: 700, height: 400 });
  await send(page, "yavaş");
  await expect(last(page)).toContainText("parça70");
  for (let i = 0; i < 5; i++) {                                    // moving up wins, whenever the next word comes
    await page.locator("#scroll").evaluate((s) => { s.scrollTop = 0; });
    await page.waitForTimeout(250);
    expect(await page.locator("#scroll").evaluate((s) => s.scrollTop)).toBe(0);
    await page.getByRole("button", { name: "En alta in" }).click();
    await expect(page.locator("#down")).toBeHidden();
  }
  await page.locator("#scroll").evaluate((s) => { s.scrollTop = 0; });
  await page.getByRole("button", { name: "En alta in" }).click();
  await expect(page.locator("#down")).toBeHidden();
  await page.getByRole("button", { name: "Durdur" }).click();
  await done(page);
});

test("attaches text and pictures, refuses what it cannot read", async ({ page }) => {
  const picker = page.locator("#picker");
  await picker.setInputFiles({ name: "tablo.xlsx", mimeType: "x", buffer: Buffer.from("PK") });
  await send(page, "bak");
  await expect(page.locator("#toast")).toContainText("tablo.xlsx açılamadı");
  await expect(page.locator("#text")).toHaveValue("bak");
  await page.getByRole("button", { name: "tablo.xlsx dosyasını çıkar" }).click();
  await picker.setInputFiles({ name: "not.txt", mimeType: "text/plain", buffer: Buffer.from("çok gizli") });
  await page.keyboard.press("Tab");
  await page.locator("#send").click();
  await expect(last(page)).toContainText("çok gizli");
  await expect(page.locator(".user .doc")).toHaveText("not.txt");
  await done(page);
  await picker.setInputFiles("e2e/fatura.png");
  await send(page, "bu ne?");
  await expect(last(page)).toContainText("Resim görüldü: 1", { timeout: 15_000 });
  await expect(page.locator(".user img")).toBeVisible();
  await expect.poll(() => page.locator(".user img").evaluate((i) => i.naturalWidth)).toBeGreaterThan(0);
});

test("a pinned chat stays on top, also after a reload", async ({ page }) => {
  const title = `sabit ${Date.now()}`;
  await send(page, title);
  await done(page);
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await send(page, "sonraki sohbet");
  await done(page);
  const row = page.locator(".chat", { hasText: title });
  await row.hover();
  await row.getByRole("button", { name: "Sabitle" }).click();
  await expect(page.locator("#chats h2").first()).toHaveText("Sabitlenenler");
  await page.reload();
  await expect(page.locator("#chats h2").first()).toHaveText("Sabitlenenler");
  await expect(row).toBeVisible();
  await row.hover();
  await row.getByRole("button", { name: "Sabitlemeyi kaldır" }).click();
  await expect(page.locator("#chats h2").first()).toHaveText("Bugün");
});

test("files of an unsent message are still there after a reload, and gone once sent", async ({ page }) => {
  const names = page.locator("#files li span");
  await page.locator("#picker").setInputFiles([
    { name: "bir.txt", mimeType: "text/plain", buffer: Buffer.from("ilk dosya") },
    { name: "iki.txt", mimeType: "text/plain", buffer: Buffer.from("ikinci dosya") }]);
  await expect(names).toHaveText(["bir.txt", "iki.txt"]);
  await page.getByRole("button", { name: "bir.txt dosyasını çıkar" }).click();
  await page.evaluate(() => new Promise((r) => { setTimeout(r, 300); }));      // the disk is written a moment later
  await page.reload();
  await expect(names).toHaveText(["iki.txt"]);
  await send(page, "bak");
  await expect(last(page)).toContainText("ikinci dosya");
  await done(page);
  await page.reload();
  await expect(page.locator("#state-text")).toHaveText("Hazır");
  await expect(names).toHaveCount(0);
});

test("a drawn picture is shown, can be saved, and goes with its answer", async ({ page }) => {
  await page.getByRole("switch", { name: "Windows" }).check();
  await page.getByRole("button", { name: "Resim çizdir" }).click();
  await expect(page.getByRole("switch", { name: "Windows" })).toBeChecked();           // drawing works beside it
  await expect(page.getByRole("textbox", { name: "Mesaj" })).toHaveValue("Şunu çiz: ");
  await send(page, "çiz: mavi kedi");
  await done(page);
  await expect(last(page)).toContainText("Resim çiziyor");
  await expect(last(page)).toContainText("Bir resim çizdim.");         // without waiting for the chat model
  const picture = last(page).locator(".drawings img");
  await expect(picture).toHaveAttribute("alt", "mavi kedi");
  await expect.poll(() => picture.evaluate((i) => i.naturalWidth)).toBe(1024);
  await expect(last(page)).not.toContainText("cizim");
  const saving = page.waitForEvent("download");
  await last(page).getByRole("link", { name: "Resmi kaydet" }).click();
  expect((await saving).suggestedFilename()).toBe("mavi kedi.jpg");

  const old = new URL(await picture.getAttribute("src"), page.url()).href;
  expect((await page.request.get(old)).status()).toBe(200);
  await page.getByRole("button", { name: "Yeniden yaz" }).click();
  await expect.poll(async () => await picture.count() === 1 && new URL(await picture.getAttribute("src"), page.url()).href !== old)
    .toBe(true);
  await done(page);
  expect((await page.request.get(old)).status()).toBe(404);

  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await page.locator(".chat .open", { hasText: "çiz: mavi kedi" }).first().click();
  await expect.poll(() => picture.evaluate((i) => i.naturalWidth)).toBe(1024);
});

test("a picture can be drawn once more in another shape", async ({ page }) => {
  await send(page, "çiz: kırmızı araba");
  await done(page);
  const pictures = last(page).locator(".drawings img");
  const shape = last(page).getByRole("combobox", { name: "Resmin şekli" });
  await expect(shape).toHaveValue("square");
  await shape.selectOption("tall");
  await last(page).getByRole("button", { name: "Yeniden çiz" }).click();
  await expect(page.getByRole("button", { name: "Durdur" })).toBeVisible();
  await expect(shape).toBeDisabled();
  await expect(pictures).toHaveCount(2);
  await done(page);
  await expect.poll(() => pictures.nth(1).evaluate((i) => [i.naturalWidth, i.naturalHeight])).toEqual([768, 1344]);
  await expect(shape.nth(0)).toBeEnabled();
  await expect(shape.nth(1)).toHaveValue("tall");
  await expect(last(page)).toContainText("Bir resim çizdim.");

  await page.reload();
  await page.locator(".chat .open", { hasText: "çiz: kırmızı araba" }).first().click();
  await expect(pictures).toHaveCount(2);
});

test("the user's own photo is changed, and the old one stays", async ({ page }) => {
  const choosing = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Fotoğraf düzenle" }).click();
  const photo = await page.evaluate(() => {
    const c = Object.assign(document.createElement("canvas"), { width: 900, height: 600 });
    c.getContext("2d").fillRect(0, 0, 900, 600);
    return c.toDataURL("image/png").split(",")[1];
  });
  await (await choosing).setFiles({ name: "araba.png", mimeType: "image/png", buffer: Buffer.from(photo, "base64") });
  await expect(page.getByRole("textbox", { name: "Mesaj" })).toHaveValue("Bu resimde şunu değiştir: ");
  await send(page, "düzenle: make it blue");
  await done(page);
  await expect(last(page)).toContainText("Resmi değiştiriyor");
  await expect(last(page)).toContainText("Resmi değiştirdim.");
  const pictures = last(page).locator(".drawings img");
  await expect.poll(() => pictures.first().evaluate((i) => [i.naturalWidth, i.naturalHeight])).toEqual([1248, 832]);
  const shape = last(page).getByRole("combobox", { name: "Resmin şekli" });
  await expect(shape).toHaveValue("same");
  await last(page).getByRole("button", { name: "Yeniden düzenle" }).click();
  await expect(pictures).toHaveCount(2);
  await done(page);
  await expect.poll(() => pictures.nth(1).evaluate((i) => i.naturalWidth)).toBe(1248);

  await page.reload();
  await page.locator(".chat .open", { hasText: "düzenle: make it blue" }).first().click();
  await expect(page.locator(".user img")).toHaveCount(1);
  await expect(last(page).getByRole("button", { name: "Yeniden düzenle" })).toHaveCount(2);
  await expect(shape.first()).toHaveValue("same");
});

test("drawing once more can be stopped, also after a look at another chat", async ({ page }) => {
  await send(page, "çiz: slow");                                       // the fake program hangs with this word
  await page.getByRole("button", { name: "Durdur" }).click();
  await done(page);
  await send(page, "çiz: gemi bekle");                                 // hangs only when it is tall
  await done(page);
  await page.route("**/api/redraw", async (route) => {                 // long enough to look around
    await new Promise((r) => { setTimeout(r, 1500); });
    return route.continue();
  });
  await last(page).getByRole("button", { name: "Yeniden çiz" }).click();
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await page.locator(".chat .open", { hasText: "çiz: slow" }).first().click();
  await expect(page.locator(".bot")).toHaveCount(2);
  await expect(last(page).locator(".drawings img")).toHaveCount(2);
  await done(page);
  await page.unroute("**/api/redraw");
  await last(page).getByRole("combobox").first().selectOption("tall");
  await last(page).getByRole("button", { name: "Yeniden çiz" }).first().click();
  await expect(last(page).locator(".wait")).toBeVisible();
  await page.waitForTimeout(500);                                      // until the program runs
  await page.getByRole("button", { name: "Durdur" }).click();
  await done(page);
  await expect(last(page).locator(".drawings img")).toHaveCount(2);
});

test("a link opens in the user's own browser, not in this window's", async ({ page, context }) => {
  const opened = [];
  await page.route("**/api/open", (route) => {        // the real one would open a page on this computer
    opened.push(route.request().postDataJSON().url);
    return route.fulfill({ json: { ok: true } });
  });
  await send(page, "biçim");
  await done(page);
  await last(page).getByRole("link", { name: "iyi" }).click();
  await expect.poll(() => opened).toEqual(["https://example.com/"]);
  await last(page).getByRole("link", { name: "iyi" }).click({ button: "middle" });
  await expect.poll(() => opened.length).toBe(2);
  expect(context.pages()).toHaveLength(1);
});

test("an answer without words says what to do", async ({ page }) => {
  await send(page, "boş");
  await done(page);
  await expect(last(page).locator(".error")).toContainText("Yeniden yaz");
  await expect(last(page).getByRole("button", { name: "Yeniden yaz" })).toBeVisible();
});

test("says what to do when the chat no longer fits", async ({ page }) => {
  await send(page, "bozuk");
  await expect(last(page).locator(".error")).toContainText("Yeni sohbet aç");
});

test("keeps the theme, and the narrow window has a menu", async ({ page }) => {
  await page.getByRole("button", { name: "Koyu temaya geç" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.setViewportSize({ width: 480, height: 800 });
  await expect(page.locator("#side")).toBeHidden();
  await page.locator("#menu").click();
  await expect(page.locator("#side")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator("#side")).toBeHidden();
  await page.locator("#menu").click();
  await page.mouse.click(440, 300);
  await expect(page.locator("#side")).toBeHidden();
  await expect(page.locator("#menu")).toHaveAttribute("aria-expanded", "false");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("a page without the window's secret gets nothing", async ({ browser }) => {
  const stranger = await browser.newContext();
  const r = await stranger.request.get(new URL("/api/chats", address()).href);
  expect(r.status()).toBe(403);
  await stranger.close();
});

test("the logo does not follow the mouse", async ({ page }) => {
  await page.goto(address());
  const look = () => page.locator("#logo").evaluate((e) => getComputedStyle(e.querySelector("svg")).transform + e.getAttribute("style"));
  await page.mouse.move(5, 5);
  const before = await look();
  await page.mouse.move(900, 500);
  await page.waitForTimeout(400);
  expect(await look()).toBe(before);
});

test("the message box shows a scrollbar only when it is full", async ({ page }) => {
  await expect(page).toHaveTitle("Kandil");
  const box = page.locator("#text");
  await expect(box).toHaveCSS("overflow-y", "hidden");
  await box.fill("bir\niki");
  await expect(box).toHaveCSS("overflow-y", "hidden");
  await box.fill("satır\n".repeat(60));
  await expect(box).toHaveCSS("overflow-y", "auto");
  await box.fill("");
  await expect(box).toHaveCSS("overflow-y", "hidden");
});

test("a click right after opening a chat is not lost while the logo moves", async ({ page }) => {
  await send(page, "taşınan logo");
  await done(page);
  await page.getByRole("button", { name: "Yeni sohbet" }).click();
  await expect(page.locator("[data-edit]")).toHaveCount(0);
  await page.waitForTimeout(900);
  await page.locator(".chat .open", { hasText: "taşınan logo" }).first().click();
  const pen = page.locator("[data-edit]");
  await pen.waitFor({ state: "attached" });
  const box = await pen.boundingBox();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);       // a real click, without waiting for calm
  await expect(page.locator("#editing")).toBeVisible();
});
