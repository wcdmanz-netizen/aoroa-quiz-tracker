// Aoroa side of the quiz move and the Essentials kit. Paste into a signed-in https://aoroa.otago.ac.nz tab.
// Pairs with moodle_quizzes.js (MedMoodle side), whose prepareQuiz() result is the input here.
//
//   await quizLink(43654, prep)          // 1. create (or reuse) the LTI link that launches the MedMoodle quiz
//   -- place it: unit → Add → Add Existing → External Tool Activity → pick the link (no API for this step) --
//   await finishQuiz(43654, prep)        // 2. hide the placed topic, set its dates, attach a grade item worth the same
//   await addEchoVideo(43654)            // Essentials: the EchoVideo Section link (Med LTI 1.1 link 36), if missing
//
// prep is {name, uuid, marks, opens, closes} as prepareQuiz returns it. Every function is safe to re-run.
// Tested on 2027d4_Surg (5 quizzes) and 2027d2_CVS (EchoVideo), 7 Dec 2026.
(() => {
  const LE = '/d2l/api/le/1.100/';
  const DEPLOYMENT = '70e724e2-c9af-47a6-bd28-83b68851bf40';      // MedMoodle LTI 1.3 deployment
  const LAUNCH = 'https://medschool.otago.ac.nz/enrol/lti/launch.php';
  const ECHO_LINK = 36;                                             // EchoVideo Section, shared from the faculty org unit
  const H = () => ({'X-Csrf-Token': localStorage['XSRF.Token']});
  const call = async (m, u, body, ct) => {
    const r = await fetch(u, {method: m, headers: Object.assign(H(), ct ? {'Content-Type': ct} : {}), body});
    const t = await r.text();
    if (!r.ok) throw new Error(`${m} ${u} ${r.status} ${t.slice(0, 300)}`);
    try { return JSON.parse(t); } catch (e) { return t; }
  };
  const links = async ou => {
    let out = [], u = LE + 'ltiadvantage/links/orgunit/' + ou + '/';
    for (let i = 0; i < 20 && u; i++) { const r = await call('GET', u); out = out.concat(r.Objects || []); u = r.Next || null; }
    return out.filter(l => l.OwnerOrgUnitId == ou);
  };
  const topics = async ou => {
    const out = [], walk = (m, path) => { (m.Topics || []).forEach(t => out.push(Object.assign(t, {path: [...path, m.Title]}))); (m.Modules || []).forEach(s => walk(s, [...path, m.Title])); };
    ((await call('GET', LE + ou + '/content/toc')).Modules || []).forEach(m => walk(m, []));
    return out;
  };

  window.quizLink = async (ou, prep) => {
    const have = (await links(ou)).find(l => (l.CustomParameters || []).some(p => p.Name === 'id' && p.Value === prep.uuid));
    if (have) return {linkId: have.LinkId, did: 'reused'};
    const l = await call('POST', LE + 'ltiadvantage/links/orgunit/' + ou + '/', JSON.stringify({DeploymentId: DEPLOYMENT, IsEnabled: true,
      Name: prep.name, Description: '', URL: LAUNCH, Type: 1, Height: null, Width: null, CustomParameters: [{Name: 'id', Value: prep.uuid}]}), 'application/json');
    return {linkId: l.LinkId, did: 'created'};
  };

  window.finishQuiz = async (ou, prep, categoryName = null) => {
    const {linkId} = await quizLink(ou, prep);
    const t = (await topics(ou)).find(x => x.ToolItemId === linkId);
    if (!t) return {name: prep.name, linkId, did: [], todo: 'place the link in Aromatawai | Assessments (Add Existing → External Tool Activity)'};
    const did = [];
    const u = LE + ou + '/content/topics/' + t.TopicId, cur = await call('GET', u);
    const want = {IsHidden: true, StartDate: prep.opens || null, EndDate: prep.closes || null, DueDate: prep.closes || null};
    if (Object.keys(want).some(k => (cur[k] || null) !== want[k])) { await call('PUT', u, JSON.stringify(Object.assign(cur, want)), 'application/json'); did.push('hidden and dated'); }
    // Grade item: reuse one with the quiz's name (the course copy often brings it), else create it; then attach the link.
    const grades = await call('GET', LE + ou + '/grades/');
    let g = grades.find(x => x.Name === prep.name);
    const cats = categoryName ? await call('GET', LE + ou + '/grades/categories/') : [];
    const catId = (cats.find(c => c.Name === categoryName) || {}).Id || (g ? g.CategoryId : 0);
    const body = x => JSON.stringify({MaxPoints: prep.marks, CanExceedMaxPoints: false, IsBonus: false, ExcludeFromFinalGradeCalculation: false,
      GradeSchemeId: x ? x.GradeSchemeId : 0, Name: prep.name, ShortName: x ? x.ShortName : prep.name.slice(0, 128), GradeType: 'Numeric', CategoryId: catId,
      Description: {Content: x ? (x.Description.Html || '') : '', Type: 'Html'}, AssociatedTool: {ToolId: t.ToolId, ToolItemId: linkId}, IsHidden: x ? x.IsHidden : true});
    if (!g) { g = await call('POST', LE + ou + '/grades/', body(null), 'application/json'); did.push('grade item created'); }
    else if (!g.AssociatedTool || g.AssociatedTool.ToolItemId !== linkId || g.MaxPoints !== prep.marks) { await call('PUT', LE + ou + '/grades/' + g.Id, body(g), 'application/json'); did.push('grade item attached'); }
    const after = await call('GET', u);
    return {name: prep.name, topicId: t.TopicId, linkId, gradeItemId: g.Id, hidden: after.IsHidden, attached: (after.AssociatedGradeItemIds || []).includes(g.Id), did};
  };

  window.addEchoVideo = async ou => {
    const all = await topics(ou);
    if (all.some(t => /EchoVideo/i.test(t.Title))) return 'already there';
    const ess = ((await call('GET', LE + ou + '/content/toc')).Modules || []).find(m => /Hirahira/.test(m.Title));
    if (!ess) throw new Error('no Mea Hirahira | Essentials unit');
    const q = await call('POST', LE + 'lti/quicklink/' + ou + '/' + ECHO_LINK, '', 'application/json');
    const r = await call('POST', LE + ou + '/content/modules/' + ess.ModuleId + '/structure/', JSON.stringify({Title: 'EchoVideo Section', ShortTitle: '',
      Type: 1, TopicType: 3, Url: q.PublicUrl, StartDate: null, EndDate: null, DueDate: null, IsHidden: false, IsLocked: false,
      OpenAsExternalResource: true, Description: null, MajorUpdate: null, MajorUpdateText: '', ResetCompletionTracking: null, Duration: null}), 'application/json');
    return 'added topic ' + r.Id;
  };
})();
