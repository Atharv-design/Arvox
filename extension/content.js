// Arvox for Chrome and Edge: reads the page and acts on it, only when Arvox asks (Arvox 0.43.0).
// It runs in the extension's own isolated world: the page's scripts cannot see or call it, and it leaves no marks in the page.
// Elements are known by a number that is valid for one reading only (a fresh token each time), so an old number can never
// press something new. Before every action the element is checked again: still there, same name, visible, enabled and not covered.
// It never reads or fills password, card or one-time-code fields, never reads cookies or storage, and never submits a form by itself.
(() => {
  try { if (window.__arvoxReader && window.__arvoxReader()) return; } catch (e) {}   // once per page; a copy left by an older, reloaded extension is dead and replaced
  const MOST = 300, TEXT_MOST = 120;
  let token = "", known = new Map(), names = new Map(), places = new Map(), lastUrl = location.href;

  const SECRET_TYPES = new Set(["password"]);
  const SECRET_AUTO = /^(cc-|one-time-code|current-password|new-password)/i;
  const ROLE_OF_TAG = { A: "link", BUTTON: "button", SELECT: "list", TEXTAREA: "text box", SUMMARY: "button", OPTION: "option", DETAILS: "group" };
  const ROLES = { button: "button", link: "link", tab: "tab", menuitem: "menu item", menuitemcheckbox: "checkbox", menuitemradio: "option",
    checkbox: "checkbox", switch: "checkbox", radio: "option", option: "option", textbox: "text box", searchbox: "text box", combobox: "text box",
    slider: "slider", spinbutton: "text box", treeitem: "tree item", listitem: "item", row: "row", gridcell: "item", heading: "heading" };

  // ------------------------------------------------------------ seeing
  const SECRET_WORDS = /\b(otp|one.?time|passcode|pass code|password|passwd|pin|cvv|cvc|cvn|security code|card number|card no|debit card|credit card|upi pin|mpin|tpin|aadhaar|pan number|verification code|verify code|auth code|2fa|totp|security answer)\b/i;
  function secret(el) {
    if (el.tagName !== "INPUT" && el.tagName !== "TEXTAREA") return false;
    if (SECRET_TYPES.has((el.type || "").toLowerCase()) || SECRET_AUTO.test(el.getAttribute("autocomplete") || "")) return true;
    const words = [el.name, el.id, el.getAttribute("aria-label"), el.getAttribute("placeholder"), ...(el.labels ? Array.from(el.labels).map(l => l.innerText) : [])].filter(Boolean).join(" ").replace(/[_-]+/g, " ");
    return SECRET_WORDS.test(words);
  }

  function visible(el) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    if (s.visibility === "hidden" || s.display === "none" || Number(s.opacity) < 0.05) return false;
    if (el.closest && el.closest("[aria-hidden='true'],[inert]")) return false;
    const vh = innerHeight, vw = innerWidth;               // on screen, or close to it (one screen below for "scroll down")
    return r.bottom > -40 && r.top < vh * 2 && r.right > 0 && r.left < vw;
  }

  function text(el, most = 200) { return (el.innerText || el.textContent || "").replace(/\s+/g, " ").trim().slice(0, most); }

  function byIds(root, ids) {
    return ids.split(/\s+/).map(id => { const x = root.getElementById ? root.getElementById(id) : null; return x ? text(x, 120) : ""; }).join(" ").trim();
  }

  function nameOf(el) {
    // close to the accessible-name rules browsers use: aria-labelledby, aria-label, <label>, alt, title, placeholder, text
    const root = el.getRootNode();
    const lb = el.getAttribute("aria-labelledby");
    if (lb) { const t = byIds(root.getElementById ? root : document, lb); if (t) return t; }
    const al = el.getAttribute("aria-label"); if (al && al.trim()) return al.trim().slice(0, 200);
    if (el.labels && el.labels.length) { const t = Array.from(el.labels).map(l => text(l, 120)).join(" ").trim(); if (t) return t; }
    if (el.tagName === "IMG" || el.getAttribute("role") === "img") { const a = el.getAttribute("alt"); if (a) return a.trim(); }
    if (el.tagName === "INPUT" && /^(submit|button|reset)$/i.test(el.type)) return (el.value || el.type).trim();
    const inner = text(el, 200);
    if (inner && !/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return inner;
    const img = el.querySelector && el.querySelector("img[alt],svg[aria-label],[aria-label]");
    if (img) { const t = img.getAttribute("alt") || img.getAttribute("aria-label"); if (t) return t.trim().slice(0, 200); }
    return (el.getAttribute("title") || el.getAttribute("placeholder") || el.getAttribute("name") || "").trim().slice(0, 200);
  }

  function roleOf(el) {
    const r = (el.getAttribute("role") || "").toLowerCase().split(" ")[0];
    if (ROLES[r]) return ROLES[r];
    if (el.isContentEditable && el === el.closest("[contenteditable]")) return "text box";
    if (el.tagName === "INPUT") {
      const t = (el.type || "text").toLowerCase();
      if (t === "checkbox") return "checkbox"; if (t === "radio") return "option";
      if (/^(submit|button|reset|image)$/.test(t)) return "button"; if (t === "range") return "slider";
      if (t === "hidden") return ""; return "text box";
    }
    if (/^H[1-6]$/.test(el.tagName)) return "heading";
    if (ROLE_OF_TAG[el.tagName]) return el.tagName === "A" && !el.hasAttribute("href") ? "" : ROLE_OF_TAG[el.tagName];
    if (el.hasAttribute("onclick") || el.hasAttribute("tabindex") && el.tabIndex >= 0 && getComputedStyle(el).cursor === "pointer") return "button";
    if (getComputedStyle(el).cursor === "pointer" && el.childElementCount <= 3 && text(el, 60) && !el.closest("a,button,[role]")) return "button";
    return "";
  }

  function stateOf(el, role) {
    if (role === "checkbox" || role === "option") {
      const c = el.getAttribute("aria-checked") || el.getAttribute("aria-selected") || el.getAttribute("aria-pressed");
      if (c === "true") return role === "checkbox" ? "on" : "selected"; if (c === "false") return role === "checkbox" ? "off" : "";
      if (typeof el.checked === "boolean") return el.checked ? (role === "checkbox" ? "on" : "selected") : (role === "checkbox" ? "off" : "");
      if (el.tagName === "OPTION") return el.selected ? "selected" : "";
    }
    if (role === "tab" && el.getAttribute("aria-selected") === "true") return "selected";
    const ex = el.getAttribute("aria-expanded"); if (ex === "true") return "expanded";
    const pr = el.getAttribute("aria-pressed"); if (pr === "true") return "on"; if (pr === "false" && role === "button") return "off";
    return "";
  }

  function disabled(el) {
    return !!(el.disabled || el.getAttribute("aria-disabled") === "true" || (el.closest && el.closest("fieldset[disabled]")));
  }

  function valueOf(el, role) {
    if (secret(el) || role !== "text box" && role !== "list") return "";
    if (el.isContentEditable) return text(el, 300);
    if (el.tagName === "SELECT") return el.selectedOptions && el.selectedOptions[0] ? text(el.selectedOptions[0], 120) : "";
    return String(el.value || "").slice(0, 300);
  }

  function* walk(root, frame) {
    // every element, through open shadow roots and same-origin frames; frame = offset of the frame in the top page
    const it = (root.ownerDocument || root).createTreeWalker(root, NodeFilter.SHOW_ELEMENT);
    let n = it.currentNode;
    while (n) {
      if (n.nodeType === 1) {
        yield [n, frame];
        if (n.shadowRoot) yield* walk(n.shadowRoot, frame);
        if (n.tagName === "IFRAME" || n.tagName === "FRAME") {
          let doc = null; try { doc = n.contentDocument; } catch (e) { doc = null; }
          const r = n.getBoundingClientRect();
          if (doc && doc.documentElement) yield* walk(doc.documentElement, { x: frame.x + r.left, y: frame.y + r.top });
          else if (r.width > 40 && r.height > 40) yield [n, frame, "closed-frame"];
        }
      }
      n = it.nextNode();
    }
  }

  function openDialog() {
    // a modal that is open: everything outside it cannot be used now, so the reading keeps only what is inside
    const all = Array.from(document.querySelectorAll("dialog[open],[aria-modal='true'],[role='dialog'],[role='alertdialog']")).filter(d => visible(d));
    return all.find(d => d.matches("dialog[open]:modal,[aria-modal='true']")) || null;
  }

  function around(el) {
    // the row, card or list item the control sits in, as a few words: a re-rendered list that put another row's
    // "Delete" in the same element is caught by this
    const c = el.closest && el.closest("li,tr,article,[role=row],[role=listitem],[role=article],[role=gridcell]");
    const link = el.closest && el.closest("a[href]"), form = el.form || (el.closest && el.closest("form"));
    return [c && c !== el ? text(c, 120) : "", roleOf(el), el.type || "", link ? link.href : "", form ? form.action || "" : ""].join("|");          // what it is and where it goes
  }

  function placeOf(el) {
    // a few words that tell two same-named buttons apart: the heading or label of the card, row or section they sit in
    let c = el.parentElement;
    for (let i = 0; c && i < 8; i++, c = c.parentElement) {
      if (/^(ARTICLE|LI|TR|SECTION|FORM|FIELDSET|ASIDE|NAV|HEADER|FOOTER|DIALOG)$/.test(c.tagName) || /^(row|listitem|article|group|region|dialog|navigation|gridcell)$/.test(c.getAttribute("role") || "")) {
        const label = c.getAttribute("aria-label") || (c.querySelector("h1,h2,h3,h4,h5,h6,[role=heading],legend,caption,strong,b,a[href]") || {}).innerText || "";
        const t = String(label).replace(/\s+/g, " ").trim();
        if (t && t !== nameOf(el)) return t.slice(0, 60);
      }
    }
    return "";
  }

  function read() {
    token = Math.random().toString(36).slice(2, 10); known = new Map(); names = new Map(); places = new Map();
    const items = [], lines = [], seenText = new Set(); let n = 0, frames = 0;
    const modal = openDialog(), found = [];
    for (const [el, frame, flag] of walk(modal || document.documentElement, { x: 0, y: 0 })) {
      if (flag === "closed-frame") { frames++; continue; }
      if (found.length >= MOST * 6) break;
      let role; try { role = roleOf(el); } catch (e) { continue; }
      if (!role) {
        if (lines.length < TEXT_MOST && /^(P|LI|SPAN|TD|TH|LABEL|STRONG|B|EM|DT|DD|FIGCAPTION|SMALL|DIV)$/.test(el.tagName) && el.childElementCount === 0
            && !(el.tagName === "LABEL" && el.control)) {                                    // a box's label is already the box's name
          const t = text(el, 160);
          if (t.length > 1 && !seenText.has(t) && visible(el)) { seenText.add(t); lines.push({ kind: "text", name: t, box: box(el, frame) }); }
        }
        continue;
      }
      if (!visible(el)) continue;
      const name = nameOf(el), isSecret = secret(el);
      if (!name && role !== "text box") continue;
      found.push([el, frame, role, name, isSecret]);
    }
    // what is on screen first, then what is just below; a long page's header links never push out what the person is looking at
    const vh = innerHeight, rank = ([el, frame]) => { const b = el.getBoundingClientRect(), top = b.top + frame.y; return top >= -20 && top < vh ? 0 : 1; };
    const kept = found.map((f, i) => [f, rank(f), i]).sort((a, b) => a[1] - b[1] || a[2] - b[2]).slice(0, MOST).sort((a, b) => a[2] - b[2]).map(x => x[0]);
    const count = new Map(); kept.forEach(f => count.set(f[3], (count.get(f[3]) || 0) + 1));
    for (const [el, frame, role, name, isSecret] of kept) {
      n++; known.set(n, el); names.set(n, name); places.set(n, around(el));
      const where = count.get(name) > 1 ? placeOf(el) : "";
      const hint = [where && "in " + where, el.getAttribute("placeholder") || el.getAttribute("title") || ""].filter(Boolean).join("; ");
      items.push({ n, kind: role, name: name.slice(0, 200), state: stateOf(el, role), value: valueOf(el, role), secret: isSecret,
                   off: disabled(el), box: box(el, frame), hint: hint.slice(0, 100),
                   tag: el.tagName.toLowerCase(), href: role === "link" && el.href ? String(el.href).slice(0, 200) : "" });
    }
    lastUrl = location.href;
    return { token, url: location.href, title: document.title, items, lines, frames_closed: frames, dialog: modal ? (modal.getAttribute("aria-label") || text(modal, 60)) : "",
             more: found.length > kept.length, origin: origin(),
             scroll: { y: scrollY, height: document.documentElement.scrollHeight, view: innerHeight },
             canvas_app: !!document.querySelector("canvas.kix-canvas-tile-content, .docs-texteventtarget-iframe") };
  }

  function box(el, frame) {
    const r = el.getBoundingClientRect();
    return [Math.round(r.left + frame.x), Math.round(r.top + frame.y), Math.round(r.right + frame.x), Math.round(r.bottom + frame.y)];
  }

  // ------------------------------------------------------------ acting
  function find(n, tok, name) {
    if (tok !== token) throw new Error("the page was read again since; look again");
    if (location.href !== lastUrl) throw new Error("the page moved on since it was read; look again");
    const el = known.get(n);
    if (!el || !el.isConnected) throw new Error("it is no longer on the page");
    const now = nameOf(el);
    if (name && now !== names.get(n)) throw new Error("its name changed, so it may be something else now");
    if (around(el) !== places.get(n)) throw new Error("the row or card around it changed; look again");
    if (disabled(el)) throw new Error("it is switched off (disabled)");
    if (secret(el)) throw new Error("password, card and code boxes are never touched");
    return el;
  }

  function uncovered(el) {
    el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) throw new Error("it is not visible");
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    const root = el.getRootNode();
    const top = (root.elementFromPoint ? root : el.ownerDocument).elementFromPoint(x, y);
    if (!top) throw new Error("it is off the screen");
    if (top === el || el.contains(top)) return { x, y };
    const label = el.labels && Array.from(el.labels).some(l => l === top || l.contains(top));          // the label of a box counts as the box
    if (label) return { x, y };
    throw new Error("something is covering it (" + (nameOf(top) || top.tagName.toLowerCase()).slice(0, 40) + ")");
  }

  function mouse(el, type, x, y, extra = {}) {
    const Ev = type.startsWith("pointer") ? PointerEvent : MouseEvent;
    el.dispatchEvent(new Ev(type, { bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y, view: el.ownerDocument.defaultView, button: 0, buttons: type.endsWith("down") ? 1 : 0, pointerType: "mouse", isPrimary: true, ...extra }));
  }

  function press(el) {
    const { x, y } = uncovered(el);
    for (const t of ["pointerover", "pointerenter", "mouseover", "pointerdown", "mousedown"]) mouse(el, t, x, y);
    if (el.focus) el.focus({ preventScroll: true });
    for (const t of ["pointerup", "mouseup"]) mouse(el, t, x, y);
    el.click();                                                   // a real click event, which every framework listens to
  }

  function setValue(el, value) {
    // React, Vue and Angular watch the native setter and the input event; contenteditable boxes take insertText
    if (el.isContentEditable) {
      el.focus(); const sel = el.ownerDocument.getSelection(); sel.selectAllChildren(el);
      if (!el.ownerDocument.execCommand("insertText", false, value)) { el.textContent = value; el.dispatchEvent(new InputEvent("input", { bubbles: true, data: value, inputType: "insertText" })); }
      return;
    }
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
    el.focus(); setter.call(el, value);
    el.dispatchEvent(new InputEvent("input", { bubbles: true, data: value, inputType: "insertText" }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function key(el, k) {
    const codes = { Enter: 13, Escape: 27, Tab: 9, ArrowDown: 40, ArrowUp: 38 };
    for (const t of ["keydown", "keypress", "keyup"]) {
      if (t === "keypress" && k !== "Enter") continue;
      el.dispatchEvent(new KeyboardEvent(t, { key: k, code: k, keyCode: codes[k], which: codes[k], bubbles: true, cancelable: true, composed: true }));
    }
  }

  function watch() {
    // starts watching the page at once (before the action, so a change made inside the click itself is seen);
    // settle() then waits until the page stops changing (or most ms) and says what changed
    const seen = { count: 0, words: [] }, waiters = [];
    const note = list => {
      for (const m of list) {
        if (m.type === "attributes" && /^(style|class)$/.test(m.attributeName)) continue;          // animations are not news
        seen.count++;
        const t = m.type === "characterData" ? (m.target.data || "") : Array.from(m.addedNodes || []).map(x => x.nodeType === 3 ? x.data : (x.innerText || x.textContent || "")).join(" ");
        const w = t.replace(/\s+/g, " ").trim().slice(0, 80);
        if (w && seen.words.length < 3 && !seen.words.includes(w)) seen.words.push(w);
      }
      waiters.forEach(f => f());
    };
    const obs = new MutationObserver(note);
    obs.observe(document.documentElement, { childList: true, subtree: true, attributes: true, characterData: true });
    return {
      seen,
      settle(most = 5000, still = 350) {
        return new Promise(done => {
          let timer = null;
          const stop = () => { clearTimeout(timer); clearTimeout(cap); waiters.length = 0; done(seen); };
          const poke = () => { clearTimeout(timer); timer = setTimeout(stop, still); };
          waiters.push(poke); poke(); const cap = setTimeout(stop, most);
        });
      },
      end() { note(obs.takeRecords()); obs.disconnect(); }
    };
  }

  async function act(a) {
    const before = { url: location.href, title: document.title, len: (document.body && document.body.innerText || "").length };
    const el = a.do === "scroll" || a.do === "key_page" ? null : find(a.n, a.token, a.name);
    let after = {};
    const w = watch();
    try {
    if (a.do === "press" || a.do === "double") {
      press(el); if (a.do === "double") { const { x, y } = uncovered(el); mouse(el, "dblclick", x, y); }
    } else if (a.do === "switch") {
      const role = roleOf(el), now = stateOf(el, role);
      if (now !== a.want) press(el);
    } else if (a.do === "hover") {
      const { x, y } = uncovered(el);
      for (const t of ["pointerover", "pointerenter", "mouseover", "mouseenter", "pointermove", "mousemove"]) mouse(el, t, x, y);
    } else if (a.do === "type" || a.do === "enter") {
      if (roleOf(el) !== "text box" && el.tagName !== "SELECT") throw new Error("that is not a text box");
      uncovered(el);
      if (el.tagName === "SELECT") {
        const opt = Array.from(el.options).find(o => text(o).toLowerCase() === String(a.text).toLowerCase()) || Array.from(el.options).find(o => text(o).toLowerCase().includes(String(a.text).toLowerCase()));
        if (!opt) throw new Error("that choice is not in the list");
        setValue(el, opt.value);
      } else setValue(el, String(a.text));
      const now = el.isContentEditable ? text(el, 2000) : String(el.value);
      if (!el.isContentEditable && now !== String(a.text) && el.tagName !== "SELECT") throw new Error("the box did not keep the text");
      if (a.do === "enter") {                                        // only for search boxes: Arvox's own code decides that
        key(el, "Enter");
        await w.settle(1500, 300);
        if (location.href === before.url && el.form && (el.type === "search" || el.getAttribute("role") === "searchbox" || /search|q|query/i.test(el.name || ""))) el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit();
      }
    } else if (a.do === "scroll") {
      window.scrollBy({ top: (a.text === "up" ? -0.8 : 0.8) * innerHeight, behavior: "instant" });
    } else if (a.do === "key_page") {
      key(document.activeElement || document.body, a.text === "escape" ? "Escape" : a.text);
    } else throw new Error("unknown action");
    await w.settle();
    } finally { w.end(); }
    const changed = w.seen;
    after = { url: location.href, title: document.title, len: (document.body && document.body.innerText || "").length };
    const proof = [];
    if (after.url !== before.url) proof.push("the page changed to " + after.url.slice(0, 120));
    if (after.title !== before.title) proof.push("the title is now " + after.title.slice(0, 80));
    if (el && el.isConnected) { const s = stateOf(el, roleOf(el)); if (s) proof.push("it is now " + s); }
    if (changed.words.length) proof.push("new on the page: " + changed.words.join(" | "));
    else if (changed.count > 0 || Math.abs(after.len - before.len) > 20) proof.push("the page changed");
    const link = el && el.closest && el.closest("a[href]"), href = link ? link.getAttribute("href") || "" : "";
    if (a.do === "press" && link && href && !/^(#|javascript:)/i.test(href) && !proof.length) proof.push("it opened " + String(link.href).slice(0, 120) + (link.target === "_blank" ? " (in a new tab)" : ""));
    const reacted = proof.length > 0 || (el && el.ownerDocument.activeElement === el);
    return { ok: true, proof, reacted, point: el && el.isConnected ? screenPoint(el) : null };
  }

  function origin() {
    // where the page's top-left corner is on the screen, in screen pixels, so boxes can be compared with Windows' own reading
    const dpr = devicePixelRatio || 1, side = Math.max(0, (outerWidth - innerWidth) / 2);
    return { x: Math.round((screenX + side) * dpr), y: Math.round((screenY + outerHeight - innerHeight - side) * dpr), scale: dpr };
  }

  function frameAddresses() {
    // where every frame on the page points, loaded or not (a payment form may still be loading when Arvox looks)
    const out = [];
    for (const [el] of walk(document.documentElement, { x: 0, y: 0 }))
      if ((el.tagName === "IFRAME" || el.tagName === "FRAME" || el.tagName === "EMBED" || el.tagName === "OBJECT") && out.length < 60) {
        const src = el.src || el.data || el.getAttribute("src") || "";
        if (src) try { out.push(new URL(src, el.ownerDocument.baseURI).href); } catch (e) {}
      }
    return out;
  }

  function show(a) {
    // draws a ring around the element for a moment, so the person sees what Arvox is about to press before saying yes
    const el = find(a.n, a.token, a.name), r = el.getBoundingClientRect();
    const ring = document.createElement("div");
    ring.style.cssText = `position:fixed;left:${r.left - 4}px;top:${r.top - 4}px;width:${r.width + 8}px;height:${r.height + 8}px;border:3px solid #ff7a1a;border-radius:8px;box-shadow:0 0 0 4px rgba(255,122,26,.25);z-index:2147483647;pointer-events:none;transition:opacity .3s`;
    (el.ownerDocument.body || el.ownerDocument.documentElement).appendChild(ring);
    setTimeout(() => { ring.style.opacity = "0"; setTimeout(() => ring.remove(), 400); }, Math.min(Number(a.ms) || 2500, 8000));
    return { ok: true };
  }

  function screenPoint(el) {
    // where the element is on the screen, for a real mouse click when a page ignores script clicks. Only a hint: Arvox asks Windows
    // what is really at that point before it clicks, and clicks only when Windows names the same thing.
    let r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, w = el.ownerDocument.defaultView;
    while (w && w !== w.top) {                                      // inside same-origin frames: add each frame's place
      try { const f = w.frameElement.getBoundingClientRect(); x += f.left; y += f.top; w = w.parent; } catch (e) { break; }
    }
    const dpr = devicePixelRatio || 1, border = (outerWidth - innerWidth * (outerWidth > innerWidth ? 1 : 1)) / 2;
    const top = outerHeight - innerHeight - Math.max(0, border);
    return { x: Math.round((screenX + Math.max(0, border) + x) * dpr), y: Math.round((screenY + top + y) * dpr), approx: true };
  }

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (sender.id !== chrome.runtime.id) return;                   // only Arvox's own extension may ask
    (async () => {
      try {
        if (msg.op === "ping") return reply({ ok: true, url: location.href, frames: frameAddresses() });
        if (msg.op === "read") return reply({ ok: true, page: read() });
        if (msg.op === "act") return reply(await act(msg.args || {}));
        if (msg.op === "show") return reply(show(msg.args || {}));
        reply({ ok: false, error: "unknown request" });
      } catch (e) { reply({ ok: false, error: String(e && e.message || e).slice(0, 200) }); }
    })();
    return true;
  });
  window.__arvoxReader = () => { try { return !!chrome.runtime.id; } catch (e) { return false; } };
})();
