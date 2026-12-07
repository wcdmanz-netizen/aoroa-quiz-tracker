// Aoroa collector (read-only). Paste into the console of a signed-in https://aoroa.otago.ac.nz tab while
// `python receiver.py` runs. Click the yellow button when it appears, then run `await collect()`.
// Saves data/aoroa_courses.json: per course, the content tree, quizzes, assignments, forums, grades,
// grading system, its own LTI 1.3 links and the calendar event count.
(() => {
  const RX_ORIGIN = 'http://localhost:8765', LE = '/d2l/api/le/1.100/', LP = '/d2l/api/lp/1.64/';
  window.RXSAVED = {};
  addEventListener('message', e => { if (e.origin === RX_ORIGIN && e.data.saved) RXSAVED[e.data.saved] = e.data.status; });
  const b = Object.assign(document.createElement('button'), {textContent: 'OPEN RECEIVER'});
  b.style.cssText = 'position:fixed;top:120px;left:300px;z-index:99999;padding:20px;font-size:20px;background:#fc0';
  b.onclick = () => { window.RX = window.open(RX_ORIGIN + '/recv.html', 'rx2', 'width=400,height=300'); };
  document.body.appendChild(b);
  const send = async (name, payload) => {
    delete RXSAVED[name];
    RX.postMessage({name, payload}, RX_ORIGIN);
    for (let i = 0; i < 150 && !(name in RXSAVED); i++) await new Promise(r => setTimeout(r, 200));
    return RXSAVED[name];
  };
  const get = async u => { try { const r = await fetch(u); return r.ok ? await r.json() : {_err: r.status}; } catch (e) { return {_err: String(e)}; } };
  const urlType = u => !u ? '' : /type=lti/.test(u) ? 'lti' : /type=quiz/.test(u) ? 'quiz' : /type=dropbox/.test(u) ? 'dropbox'
    : /type=discuss/.test(u) ? 'discuss' : /type=survey/.test(u) ? 'survey' : /^https?:/.test(u) ? 'ext:' + u.split('/')[2]
    : /\/content\/enforced\//.test(u) ? 'file' : u.slice(0, 30);
  const flat = toc => {
    const out = [];
    const walk = (m, path) => {
      out.push({k: 'M', t: m.Title, h: m.IsHidden, p: path});
      (m.Topics || []).forEach(x => out.push({k: x.TypeIdentifier, t: x.Title, h: x.IsHidden, p: path + '/' + m.Title, u: urlType(x.Url),
        f: (x.Url || '').split('/').pop().slice(0, 80), tool: x.ToolId, g: x.GradeItemId, mod: (x.LastModifiedDate || '').slice(0, 10)}));
      (m.Modules || []).forEach(c => walk(c, path + '/' + m.Title));
    };
    (toc.Modules || []).forEach(m => walk(m, ''));
    return out;
  };
  const one = async id => {
    const o = {}, c = await get(LP + 'courses/' + id);
    o.course = c._err ? c : {code: c.Code, name: c.Name, active: c.IsActive, start: c.StartDate, end: c.EndDate,
      dept: c.Department && c.Department.Name, template: c.CourseTemplate && c.CourseTemplate.Code};
    const toc = await get(LE + id + '/content/toc'); o.items = toc._err ? toc : flat(toc);
    const q = await get(LE + id + '/quizzes/'); o.quizzes = q._err ? q : (q.Objects || []).map(x => ({n: x.Name, a: x.IsActive, g: x.GradeItemId}));
    const d = await get(LE + id + '/dropbox/folders/'); o.dropbox = d._err ? d : d.map(x => ({n: x.Name, h: x.IsHidden, g: x.GradeItemId, due: x.DueDate}));
    const f = await get(LE + id + '/discussions/forums/'); o.forums = f._err ? f : f.map(x => x.Name);
    const gr = await get(LE + id + '/grades/'); o.grades = gr._err ? gr : gr.map(x => ({n: x.Name, t: x.GradeType, w: x.Weight, tool: x.AssociatedTool && x.AssociatedTool.ToolId}));
    o.gradeSystem = (await get(LE + id + '/grades/setup/')).GradingSystem;
    let L = [], u = LE + 'ltiadvantage/links/orgunit/' + id + '/';
    for (let i = 0; i < 10 && u; i++) { const r = await get(u); if (r._err) break; L = L.concat(r.Objects || []); u = r.Next; }
    o.lti = L.filter(l => l.OwnerOrgUnitId == id).map(l => ({n: l.Name, host: (l.URL || '').split('/')[2]}));
    const cal = await get(LE + id + '/calendar/events/'); o.calendar = cal._err ? cal : cal.length;
    return o;
  };
  window.collect = async (codePattern = /^202[67]([a-z]\d)?_/) => {
    // myenrollments ignores ?search=, so page through every course offering the account can see.
    const all = []; let bm = '';
    do {
      const r = await get(LP + 'enrollments/myenrollments/?orgUnitTypeId=3' + (bm ? '&bookmark=' + bm : ''));
      r.Items.forEach(i => all.push([i.OrgUnit.Id, i.OrgUnit.Code]));
      bm = r.PagingInfo.HasMoreItems ? r.PagingInfo.Bookmark : '';
    } while (bm);
    const sel = [...new Map(all.filter(o => codePattern.test(o[1]) && !/_(S1|S2|SS|FY|N1|A1)/.test(o[1])).map(o => [o[0], o])).values()];
    const out = {}; let i = 0;
    await Promise.all(Array.from({length: 8}, async () => { while (i < sel.length) { const c = sel[i++]; out[c[0]] = await one(c[0]); } }));
    return send('aoroa_courses.json', out);
  };
})();
