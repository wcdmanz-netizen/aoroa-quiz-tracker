// One call per paper, Aoroa side: copy staging → 2027, remove dead links (Med rule), add the template units, add EchoVideo.
// Paste after aoroa_quizzes.js (it uses addEchoVideo) in a signed-in https://aoroa.otago.ac.nz tab:
//   await findCourses('2027d2_Blood')     // → {staging: {id, code}, target: {id, code}}
//   await migrateAoroa('2027d2_Blood')    // refuses if the 2027 course already has content
// Same copy settings as the wizard: every component but quizzes and the question library, dates +364 days.
(() => {
  const LE = '/d2l/api/le/1.100/', LP = '/d2l/api/lp/1.64/';
  const COMPONENTS = ['Content', 'CourseFiles', 'Dropbox', 'Discussions', 'Grades', 'Rubrics', 'ReleaseConditions', 'IntelligentAgents',
    'Checklists', 'Surveys', 'SelfAssessments', 'Schedule', 'Links', 'Glossary', 'Faq', 'Groups', 'LtiLink', 'LtiTP', 'Awards', 'Competencies',
    'LearningOutcomes', 'CompletionTracking', 'AttendanceRegisters'];
  const UNITS = ['Mea Hirahira | Essentials', 'Aromatawai | Assessments'];
  const H = () => ({'X-Csrf-Token': localStorage['XSRF.Token']});
  const call = async (m, u, body, ct) => {
    const r = await fetch(u, {method: m, headers: Object.assign(H(), ct ? {'Content-Type': ct} : {}), body});
    const t = await r.text();
    if (!r.ok) throw new Error(`${m} ${u} ${r.status} ${t.slice(0, 200)}`);
    try { return JSON.parse(t); } catch (e) { return t; }
  };
  const flat = async ou => {
    const out = [], w = m => { (m.Topics || []).forEach(t => out.push(t)); (m.Modules || []).forEach(w); };
    ((await call('GET', LE + ou + '/content/toc')).Modules || []).forEach(w);
    return out;
  };
  window.findCourses = async code => {
    const want = [code.replace(/^2027/, '2026'), code], found = {};
    let u = LP + 'enrollments/myenrollments/?orgUnitTypeId=3&search=' + encodeURIComponent(code.split('_')[1]);
    for (let i = 0; i < 10 && u; i++) {
      const r = await call('GET', u);
      for (const it of r.Items || []) { const o = it.OrgUnit; if (want.includes(o.Code)) found[o.Code] = {id: o.Id, code: o.Code, name: o.Name}; }
      u = r.PagingInfo && r.PagingInfo.HasMoreItems ? LP + 'enrollments/myenrollments/?orgUnitTypeId=3&search=' + encodeURIComponent(code.split('_')[1]) + '&bookmark=' + r.PagingInfo.Bookmark : null;
    }
    return {staging: found[want[0]] || null, target: found[want[1]] || null};
  };
  // src and ou: the staging and 2027 course ids (data/aoroa_courses.json has them when findCourses can't see the course).
  window.migrateAoroa = async (code, src, ou) => {
    const log = [], c = {staging: {code: code.replace(/^2027/, '2026')}};
    const have = await flat(ou);
    if (have.length) throw new Error(`${code} (${ou}) already has ${have.length} topics: not copying over it`);
    const job = await call('POST', LE + 'import/' + ou + '/copy/', JSON.stringify({SourceOrgUnitId: src, Components: COMPONENTS, CallbackUrl: null, DaysToOffsetDates: 364}), 'application/json');
    const t0 = Date.now(); let status = 'PENDING';
    while (!['COMPLETE', 'COMPLETE_WITH_ERRORS', 'FAILED', 'CANCELLED'].includes(status)) {
      if (Date.now() - t0 > 40 * 60e3) throw new Error('copy still running after 40 minutes');
      await new Promise(r => setTimeout(r, 5000));
      status = (await call('GET', LE + 'import/' + ou + '/copy/' + encodeURIComponent(job.JobToken))).Status;
    }
    if (status === 'FAILED' || status === 'CANCELLED') throw new Error('copy ' + status);
    log.push(`copied ${c.staging.code} (${src}) → ${code} (${ou}): ${status.toLowerCase()} in ${Math.round((Date.now() - t0) / 1000)} s`);
    // Med rule: remove dead links (Aoroa quiz links, since quizzes stay in MedMoodle, and Moodle link codes left by the import).
    const topics = await flat(ou), dead = topics.filter(t => /type=quiz\b/i.test(t.Url || '') || /\$@[A-Z]+\*?\d*@\$/.test(t.Url || ''));
    for (const t of dead) await call('DELETE', LE + ou + '/content/topics/' + t.TopicId);
    if (dead.length) log.push(`removed ${dead.length} dead link(s): ` + dead.map(t => t.Title).join('; '));
    const root = await call('GET', LE + ou + '/content/root/');
    for (const u of UNITS) if (!root.some(m => m.Title === u)) {
      await call('POST', LE + ou + '/content/root/', JSON.stringify({Title: u, ShortTitle: '', Type: 0, ModuleStartDate: null, ModuleEndDate: null,
        ModuleDueDate: null, IsHidden: false, IsLocked: false, Description: null, Duration: null}), 'application/json');
      log.push('added unit ' + u);
    }
    log.push('EchoVideo: ' + await addEchoVideo(ou));
    const after = await flat(ou);
    return {code, ou, staging: src, topics: after.length, log};
  };
})();
