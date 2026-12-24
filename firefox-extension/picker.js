// Tokens are local to one native port. Browser IDs never authorize a request.
function attachPicker(native) {
  const tokens = new Map();
  const windows = new Map();
  function handle(map, id) {
    if (!map.has(id)) map.set(id, crypto.randomUUID());
    return map.get(id);
  }
  const forgetTab = id => tokens.delete(id);
  const forgetWindow = id => windows.delete(id);
  browser.tabs.onRemoved.addListener(forgetTab);
  browser.windows.onRemoved.addListener(forgetWindow);
  native.onDisconnect.addListener(() => {
    browser.tabs.onRemoved.removeListener(forgetTab);
    browser.windows.onRemoved.removeListener(forgetWindow);
  });

  function eligible(tab) {
    if (tab.incognito || tab.hidden || !tab.url) return null;
    const safe = redact(tab.url);
    if (!safe) return null;
    const url = new URL(safe.url);
    return url.username || url.password ? null : safe.url;
  }

  async function list() {
    const rows = [];
    for (const win of await browser.windows.getAll({populate:true, windowTypes:["normal"]})) {
      if (win.incognito) continue;
      for (const tab of win.tabs) {
        const url = eligible(tab);
        if (!url) continue;
        rows.push({id:handle(tokens, tab.id), title:tab.title || "", url,
          active:tab.active, window_id:win.id, window_handle:handle(windows, win.id)});
      }
    }
    return rows;
  }

  async function focus(token) {
    const id = [...tokens.keys()].find(key => tokens.get(key) === token);
    if (id === undefined) throw Error("stale");
    const tab = await browser.tabs.get(id);
    const win = await browser.windows.get(tab.windowId);
    if (!eligible(tab) || win.incognito || win.type !== "normal" || native !== port)
      throw Error("ineligible");
    await browser.tabs.update(id, {active:true});
    const current = await browser.tabs.get(id);
    if (!current.active || !eligible(current) || current.windowId !== win.id || native !== port)
      throw Error("selection changed");
    await browser.windows.update(win.id, {focused:true});
    const owner = await browser.windows.get(win.id, {populate:true});
    const selected = owner.tabs.find(t => t.active);
    if (owner.incognito || selected?.id !== id || !eligible(selected) || tokens.get(id) !== token)
      throw Error("stale");
    return {selected:true, focus_requested:true, window_id:owner.id,
      window_handle:handle(windows, owner.id), marker:null,
      foxmacs_tagged:!!owner.title?.startsWith(`[ff:${owner.id}] `)};
  }

  native.onMessage.addListener(async msg => {
    if (msg?.type !== "picker") return;
    const reply = {type:"picker-result", request:msg.request, ok:false};
    try {
      const data = msg.op === "tabs" ? await list() : await focus(msg.token);
      if (new TextEncoder().encode(JSON.stringify(data)).length <= 512 * 1024)
        Object.assign(reply, {ok:true, data});
    } catch {
      // No tab metadata in diagnostics or errors.
    }
    if (native === port) native.postMessage(reply);
  });
  native.postMessage({type:"picker-ready"});
}
