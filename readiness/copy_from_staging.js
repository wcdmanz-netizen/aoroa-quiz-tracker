// Copy-from-staging prototype. Paste into the console of a signed-in https://aoroa.otago.ac.nz tab.
//
//   await plan(SRC, DEST)                 // read-only: lists staging modules/files and what DEST already has
//   await build(SRC, TARGET, wrapperTitle)  // copies staging files into a new wrapper module in TARGET
//
// SRC is the 2026 staging course (e.g. 41298 for 2026d2_CVS), DEST the 2027 course it is for (43540),
// TARGET where to build (a practice paper while testing, e.g. 27981). Files are copied byte for byte with
// their title and visibility; items already in DEST (same title, case/punctuation ignored) are skipped.
// Quicklinks (forums, quizzes), LTI links and empty modules are listed, not copied.
// Tried 7 Dec 2026: 2026d2_CVS -> David's practice paper, 22 files, all identical to the source.
(() => {
  const LE = '/d2l/api/le/1.100/';
  const H = () => ({'X-Csrf-Token': localStorage['XSRF.Token']});
  const api = async (m, u, body, ct) => {
    const r = await fetch(u, {method: m, headers: Object.assign(H(), ct ? {'Content-Type': ct} : {}), body});
    const t = await r.text();
    if (!r.ok) throw new Error(`${m} ${u} ${r.status} ${t.slice(0, 300)}`);
    try { return JSON.parse(t); } catch (e) { return t; }
  };
  const norm = s => (s || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]/g, '');
  const tree = async id => (await api('GET', LE + id + '/content/toc')).Modules || [];
  const titles = mods => { const s = new Set(); const w = m => { (m.Topics || []).forEach(t => s.add(norm(t.Title))); (m.Modules || []).forEach(w); }; mods.forEach(w); return s; };
  // Module fields: Description must be null (a {Content, Type} object is rejected with an empty 400).
  const module = (title, hidden) => JSON.stringify({Title: title, ShortTitle: '', Type: 0, ModuleStartDate: null, ModuleEndDate: null,
    ModuleDueDate: null, IsHidden: !!hidden, IsLocked: false, Description: null, Duration: null});

  window.plan = async (src, dest) => {
    const have = titles(await tree(dest)), rows = [];
    const walk = (m, path) => {
      (m.Topics || []).forEach(t => rows.push({path, title: t.Title, hidden: t.IsHidden, type: t.TypeIdentifier,
        action: have.has(norm(t.Title)) ? 'already in 2027' : t.TypeIdentifier === 'File' ? 'copy' : 'list for a person'}));
      (m.Modules || []).forEach(c => walk(c, path + ' / ' + c.Title));
    };
    (await tree(src)).forEach(m => walk(m, m.Title));
    console.table(rows);
    return rows;
  };

  const copyFile = async (src, target, folder, topicId, moduleId) => {
    const t = await api('GET', LE + src + '/content/topics/' + topicId);
    const blob = await fetch(LE + src + '/content/topics/' + topicId + '/file').then(r => { if (!r.ok) throw new Error('file ' + r.status); return r.blob(); });
    const fname = decodeURIComponent(t.Url.split('/').pop());
    const data = {Title: t.Title, ShortTitle: '', Type: 1, TopicType: 1, Url: folder + fname, StartDate: null, EndDate: null, DueDate: null,
      IsHidden: t.IsHidden, IsLocked: false, OpenAsExternalResource: null, Description: null, MajorUpdate: null, MajorUpdateText: '',
      ResetCompletionTracking: null, Duration: null};
    const b = 'xxB' + Math.random().toString(36).slice(2);
    const body = new Blob([`--${b}\r\nContent-Type: application/json\r\n\r\n${JSON.stringify(data)}\r\n--${b}\r\n` +
      `Content-Disposition: form-data; name="file"; filename="${fname.replace(/"/g, '')}"\r\nContent-Type: ${blob.type || 'application/octet-stream'}\r\n\r\n`,
      blob, `\r\n--${b}--\r\n`]);
    const r = await api('POST', LE + target + '/content/modules/' + moduleId + '/structure/', body, 'multipart/mixed; boundary=' + b);
    return {id: r.Id, title: r.Title, bytes: blob.size};
  };

  window.build = async (src, target, wrapperTitle, dest = null) => {
    const c = await api('GET', '/d2l/api/lp/1.64/courses/' + target);
    const folder = `/content/enforced/${target}-${c.Code}/${norm(wrapperTitle).slice(0, 30)}/`;
    const have = dest ? titles(await tree(dest)) : new Set();
    const root = await api('POST', LE + target + '/content/root/', module(wrapperTitle, false), 'application/json');
    const log = {root: root.Id, copied: [], skipped: [], failed: []};
    const walk = async (m, parentId) => {
      if (m.IsHidden) { log.skipped.push('hidden module: ' + m.Title); return; }
      const mod = await api('POST', LE + target + '/content/modules/' + parentId + '/structure/', module(m.Title, false), 'application/json');
      for (const t of m.Topics || []) {
        if (t.TypeIdentifier !== 'File') { log.skipped.push(`${t.TypeIdentifier}: ${t.Title}`); continue; }
        if (have.has(norm(t.Title))) { log.skipped.push('already in 2027: ' + t.Title); continue; }
        try { log.copied.push(await copyFile(src, target, folder, t.TopicId, mod.Id)); }
        catch (e) { log.failed.push(t.Title + ': ' + String(e).slice(0, 200)); }
      }
      for (const s of m.Modules || []) await walk(s, mod.Id);
    };
    for (const m of await tree(src)) await walk(m, root.Id);
    window.lastBuild = log;
    return log;
  };
})();
