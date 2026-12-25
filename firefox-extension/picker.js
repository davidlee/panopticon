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
  // Mark a window as Foxmacs does, unless it is marked, and have the host name
  // it in orrery. Both write the same text, so neither undoes the other.
  async function announce({id}) {
    try {
      const win = await browser.windows.get(id);
      if (win.incognito || win.type !== "normal" || native !== port) return;
      const marker = `[ff:${id}] `;
      if (!win.title?.startsWith(marker))
        await browser.windows.update(id, {titlePreface:marker});
      native.postMessage({type:"picker-windows",
        windows:[{window_id:id, window_handle:handle(windows, id)}]});
    } catch {
      // A window that closed, or a port that went away: nothing to name.
    }
  }
  browser.tabs.onRemoved.addListener(forgetTab);
  browser.windows.onRemoved.addListener(forgetWindow);
  browser.windows.onCreated.addListener(announce);
  native.onDisconnect.addListener(() => {
    browser.tabs.onRemoved.removeListener(forgetTab);
    browser.windows.onRemoved.removeListener(forgetWindow);
    browser.windows.onCreated.removeListener(announce);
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

  // Keep original destinations local to this connection, across incremental searches.
  const destinations = new Map();
  async function search({text, startTime, maxResults}) {
    const items = await browser.history.search({text, startTime, maxResults});
    const rows = [];
    for (const item of items) {
      const url = eligible(item);
      if (!url) continue;
      const id = crypto.randomUUID();
      destinations.set(id, item.url);
      if (destinations.size > 10000) destinations.delete(destinations.keys().next().value);
      const {title = "", lastVisitTime, visitCount, typedCount} = item;
      rows.push({id, title, url, lastVisitTime, visitCount, typedCount});
    }
    return rows;
  }

  async function selectHistory(token, newWindow) {
    const original = destinations.get(token);
    if (!original) throw Error("stale");
    const url = eligible({url:original});
    if (!url) throw Error("ineligible");
    if (!newWindow) {
      const matches = (await list()).filter(tab => tab.url === url);
      const match = matches.find(tab => tab.active) || matches[0];
      if (match) return focus(match.id, url);
    }
    if (native !== port) throw Error("stale");
    const win = await browser.windows.create({url:original, incognito:false});
    return focusResult(await browser.windows.get(win.id, {populate:true}));
  }

  async function focus(token, expectedUrl) {
    const id = [...tokens.keys()].find(key => tokens.get(key) === token);
    if (id === undefined) throw Error("stale");
    const tab = await browser.tabs.get(id);
    const win = await browser.windows.get(tab.windowId);
    if (!eligible(tab) || win.incognito || win.type !== "normal" || native !== port)
      throw Error("ineligible");
    if (expectedUrl && eligible(tab) !== expectedUrl) throw Error("changed");
    await browser.tabs.update(id, {active:true});
    const current = await browser.tabs.get(id);
    if (!current.active || !eligible(current) || current.windowId !== win.id || native !== port)
      throw Error("selection changed");
    await browser.windows.update(win.id, {focused:true});
    const owner = await browser.windows.get(win.id, {populate:true});
    const selected = owner.tabs.find(t => t.active);
    if (owner.incognito || selected?.id !== id || !eligible(selected) || tokens.get(id) !== token)
      throw Error("stale");
    if (expectedUrl && eligible(selected) !== expectedUrl) throw Error("changed");
    return focusResult(owner);
  }

  function focusResult(owner) {
    if (native !== port || owner.incognito || owner.type !== "normal") throw Error("stale");
    return {selected:true, focus_requested:true, window_id:owner.id,
      window_handle:handle(windows, owner.id), marker:null,
      foxmacs_tagged:!!owner.title?.startsWith(`[ff:${owner.id}] `)};
  }

  native.onMessage.addListener(async msg => {
    if (msg?.type !== "picker") return;
    const reply = {type:"picker-result", request:msg.request, ok:false};
    try {
      let data;
      switch (msg.op) {
        case "tabs": data = await list(); break;
        case "focus-tab": data = await focus(msg.token); break;
        case "history-search": data = await search(msg); break;
        case "history-select": data = await selectHistory(msg.token, msg.newWindow); break;
        default: throw Error("unknown operation");
      }
      if (new TextEncoder().encode(JSON.stringify(data)).length <= 512 * 1024)
        Object.assign(reply, {ok:true, data});
    } catch {
      // No tab metadata in diagnostics or errors.
    }
    if (native === port) native.postMessage(reply);
  });
  native.postMessage({type:"picker-ready"});
  browser.windows.getAll({windowTypes:["normal"]}).then(all => all.forEach(announce), () => {});
}
