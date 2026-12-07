// Collectors for the Moodle → Brightspace validation (validate.py). Read-only.
//
// In a signed-in MedMoodle tab, after moodle_quizzes.js, with the receiver popup open (RX):
//   await collectMoodle('2027d4_Surg', 3166, 3317)    // paper code, 2026 course, 2027 course
// In a signed-in Aoroa tab with the receiver popup open (RX) and the api() helper:
//   await collectAoroa('2027d4_Surg', 43654)
// Each saves data/validate_<moodle|aoroa>_<code>.json. Then: python validate.py 2027d4_Surg
(() => {
  const RX_ORIGIN = 'http://localhost:8765';
  const send = async (name, payload) => {
    let saved = null;
    const L = e => { if (e.origin === RX_ORIGIN && e.data && e.data.saved === name) saved = e.data.status; };
    addEventListener('message', L);
    RX.postMessage({name, payload}, RX_ORIGIN);
    for (let i = 0; i < 150 && saved === null; i++) await new Promise(r => setTimeout(r, 200));
    removeEventListener('message', L);
    return saved;
  };

  if (location.host === 'medschool.otago.ac.nz') {
    const call = async (methodname, args) => {
      const r = await fetch(`/lib/ajax/service.php?sesskey=${M.cfg.sesskey}&info=${methodname}`, {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify([{index: 0, methodname, args}])}).then(r => r.json());
      if (r[0].error) throw new Error(methodname + ': ' + JSON.stringify(r[0].exception));
      return r[0].data;
    };
    const parse = h => new DOMParser().parseFromString(h, 'text/html');
    // Assignment settings that a Brightspace folder must match. Dates are read as the form shows them (local time).
    const assignSettings = async cmid => {
      const f = [...parse(await (await fetch('/course/modedit.php?update=' + cmid)).text()).querySelectorAll('form')]
        .find(x => /modedit\.php/.test(x.getAttribute('action') || ''));
      if (!f) return null;
      const fd = new FormData(f), o = {name: String(fd.get('name'))};
      for (const k of ['allowsubmissionsfromdate', 'duedate', 'cutoffdate', 'gradingduedate'])
        o[k] = fd.get(k + '[enabled]') === '1' ? new Date(+fd.get(k + '[year]'), fd.get(k + '[month]') - 1, +fd.get(k + '[day]'), +fd.get(k + '[hour]'), +fd.get(k + '[minute]')).toISOString() : null;
      o.grade = fd.get('grade[modgrade_point]') || fd.get('grade');
      o.availability = String(fd.get('availabilityconditionsjson') || '');
      return o;
    };
    const tools = async courseid => [...parse(await (await fetch('/enrol/lti/index.php?courseid=' + courseid)).text()).querySelectorAll('table tbody tr')]
      .map(tr => ({name: tr.cells[0] && tr.cells[0].innerText.trim().replace(/^[^:]+:\s*/, ''),
        uuid: (tr.innerHTML.match(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/) || [])[0]})).filter(t => t.name);
    const course = async (courseid, detail) => {
      const st = JSON.parse(await call('core_courseformat_get_state', {courseid}));
      const secName = Object.fromEntries(st.section.map(s => [s.id, s.title]));
      const groups = await call('core_group_get_course_groups', {courseid}).catch(() => []);
      const cms = [];
      for (const m of st.cm) {
        const c = {id: String(m.id), module: m.module, name: m.name, section: secName[m.sectionid], visible: !!m.visible};
        if (detail && m.module === 'quiz') c.quiz = await quizSettings(m.id);
        if (detail && m.module === 'assign') c.assign = await assignSettings(m.id);
        cms.push(c);
      }
      return {id: courseid, groups: groups.map(g => ({id: g.id, name: g.name})), cms, tools: await tools(courseid)};
    };
    window.collectMoodle = async (code, c2026, c2027) => {
      const out = {code, at: new Date().toISOString(), source: await course(c2026, true), target: await course(c2027, true)};
      return send(`validate_moodle_${code}.json`, out);
    };
  } else {
    const LE = '/d2l/api/le/1.100/', LP = '/d2l/api/lp/1.64/';
    const pages = async u => { let out = []; for (let i = 0; i < 20 && u; i++) { const r = await api('GET', u); out = out.concat(r.Objects || r.Items || (Array.isArray(r) ? r : [])); u = r.Next || null; } return out; };
    window.collectAoroa = async (code, ou) => {
      const toc = await api('GET', LE + ou + '/content/toc');
      const topics = [];
      const walk = (m, path, hidden) => {
        const p = [...path, m.Title], h = hidden || m.IsHidden;
        for (const t of m.Topics || []) topics.push({id: t.TopicId, title: t.Title, path: p, hidden: !!(t.IsHidden || h), ownHidden: !!t.IsHidden,
          toolItemId: t.ToolItemId || null, toolId: t.ToolId || null, url: t.Url || '', start: t.StartDateTime || null, end: t.EndDateTime || null, due: t.DueDateTime || null});
        for (const s of m.Modules || []) walk(s, p, h);
      };
      (toc.Modules || []).forEach(m => walk(m, [], false));
      // The toc omits some topic fields; read each tool topic for its dates and grade association.
      for (const t of topics.filter(t => t.toolId)) {
        const d = await api('GET', LE + ou + '/content/topics/' + t.id);
        Object.assign(t, {start: d.StartDate, end: d.EndDate, due: d.DueDate, gradeItemIds: d.AssociatedGradeItemIds || [], gradeItemId: d.GradeItemId});
      }
      const links = (await pages(LE + 'ltiadvantage/links/orgunit/' + ou + '/')).filter(l => l.OwnerOrgUnitId == ou)
        .map(l => ({id: l.LinkId, name: l.Name, uuid: ((l.CustomParameters || []).find(p => p.Name === 'id') || {}).Value || null}));
      const grades = await api('GET', LE + ou + '/grades/');
      const cats = await api('GET', LE + ou + '/grades/categories/').catch(() => []);
      const folders = await api('GET', LE + ou + '/dropbox/folders/');
      const quizzes = (await api('GET', LE + ou + '/quizzes/')).Objects || [];
      const groupCats = await api('GET', LP + ou + '/groupcategories/').catch(() => []);
      const groups = [];
      for (const gc of groupCats) for (const g of await api('GET', LP + ou + '/groupcategories/' + gc.GroupCategoryId + '/groups/').catch(() => []))
        groups.push({category: gc.Name, name: g.Name, members: (g.Enrollments || []).length});
      const out = {code, ou, at: new Date().toISOString(), topics, links,
        grades: grades.map(g => ({id: g.Id, name: g.Name, max: g.MaxPoints, category: g.CategoryId, type: g.GradeType})),
        categories: cats.map(c => ({id: c.Id, name: c.Name})),
        folders: folders.map(f => ({id: f.Id, name: f.Name, due: f.DueDate, start: f.Availability && f.Availability.StartDate, end: f.Availability && f.Availability.EndDate,
          gradeItemId: f.GradeItemId, max: f.Assessment && f.Assessment.ScoreDenominator, hidden: f.IsHidden})),
        quizzes: quizzes.map(q => ({id: q.QuizId, name: q.Name, active: q.IsActive})), groups};
      return send(`validate_aoroa_${code}.json`, out);
    };
  }
})();
