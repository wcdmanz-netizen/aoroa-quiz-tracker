// MedMoodle quiz mover. Paste into the console of a signed-in https://medschool.otago.ac.nz tab, then:
//   await prepareQuiz(3317, 3166, 301822)          // 2027 course id, 2026 course id, 2026 quiz cmid
// It copies one quiz from last year's course into the 2027 course (Moodle Import, that quiz and its section only),
// hides it at once, moves its open/close dates forward 364 days (the same shift as the Aoroa copy), publishes it
// as an LTI 1.3 tool, and compares every setting with last year's quiz. It returns what Aoroa needs (the tool's id
// for the link, the dates, the marks) and a list of anything that did not carry over.
// Each step runs as the signed-in person. Tested on 2027d4_Surg (First Quarter MCQ) on 7 Dec 2026.
(() => {
  const parse = h => new DOMParser().parseFromString(h, 'text/html');
  const call = async (methodname, args) => {
    const r = await fetch(`/lib/ajax/service.php?sesskey=${M.cfg.sesskey}&info=${methodname}`, {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify([{index: 0, methodname, args}])}).then(r => r.json());
    if (r[0].error) throw new Error(methodname + ': ' + JSON.stringify(r[0].exception));
    return r[0].data;
  };
  const state = async courseid => JSON.parse(await call('core_courseformat_get_state', {courseid}));

  // Moodle Import, driven through its own forms: course -> initial settings -> schema -> confirm -> perform.
  window.importActivities = async (target, source, cmids, go = false) => {
    const form = d => [...d.querySelectorAll('form')].find(f => /backup\/import\.php/.test(f.getAttribute('action') || ''));
    const submit = async f => parse(await (await fetch('/backup/import.php', {method: 'POST', body: new FormData(f)})).text());
    const stage = d => [...d.querySelectorAll('.backup_progress .backup_stage_current')].map(x => x.innerText).join();
    let d = parse(await (await fetch(`/backup/import.php?id=${target}&importid=${source}`)).text());
    const log = [stage(d)];
    d = await submit(form(d)); log.push(stage(d));
    const f = form(d), keep = new Set(cmids.map(String));
    const src = await state(source), secOf = Object.fromEntries(src.cm.map(m => [String(m.id), String(m.sectionid)]));
    const keepSec = new Set(cmids.map(c => secOf[c]));
    for (const e of f.elements) {
      if (e.type !== 'checkbox') continue;
      let m;
      if ((m = e.name.match(/^setting_activity_.*_(\d+)_included$/))) e.checked = keep.has(m[1]);
      else if ((m = e.name.match(/^setting_section_section_(\d+)_included$/))) e.checked = keepSec.has(m[1]);
      else if (/_userinfo$/.test(e.name)) e.checked = false;
    }
    const chosen = [...f.elements].filter(e => e.type === 'checkbox' && e.checked && /_included$/.test(e.name)).map(e => e.name);
    d = await submit(f); log.push(stage(d));
    if (!go) return {log, chosen, note: 'stopped before Perform import'};
    d = await submit(form(d)); log.push(stage(d));
    return {log, chosen};
  };

  // Every setting a person would check, read from the quiz's own edit form. The password is reported as set or
  // not, never copied out.
  window.quizSettings = async cmid => {
    const f = [...parse(await (await fetch('/course/modedit.php?update=' + cmid)).text()).querySelectorAll('form')]
      .find(x => /modedit\.php/.test(x.getAttribute('action') || ''));
    const fd = new FormData(f), o = {};
    for (const k of ['name', 'grade', 'gradepass', 'attempts', 'grademethod', 'timelimit[number]', 'timelimit[timeunit]', 'overduehandling',
      'browsersecurity', 'subnet', 'groupmode', 'groupingid', 'completion', 'completionusegrade', 'completionpassgrade',
      'availabilityconditionsjson', 'navmethod', 'shuffleanswers', 'preferredbehaviour', 'questionsperpage', 'decimalpoints', 'cmidnumber'])
      if (fd.has(k)) o[k] = String(fd.get(k));
    o.password = fd.get('quizpassword') ? 'set' : 'none';
    for (const k of ['timeopen', 'timeclose'])
      o[k] = fd.get(k + '[enabled]') === '1' ? new Date(+fd.get(k + '[year]'), fd.get(k + '[month]') - 1, +fd.get(k + '[day]'), +fd.get(k + '[hour]'), +fd.get(k + '[minute]')).toISOString() : null;
    const gc = f.elements['gradecat']; o.gradecat = gc ? gc.options[gc.selectedIndex].text : null;
    o.reviewOptions = [...fd.keys()].filter(k => /^(attempt|correctness|marks|specificfeedback|generalfeedback|rightanswer|overallfeedback)/.test(k)).sort().join(',');
    const ed = parse(await (await fetch('/mod/quiz/edit.php?cmid=' + cmid)).text());
    o.questions = ed.querySelectorAll('li.slot').length;
    return o;
  };

  window.shiftQuizDates = async (cmid, days) => {
    const f = [...parse(await (await fetch('/course/modedit.php?update=' + cmid)).text()).querySelectorAll('form')]
      .find(x => /modedit\.php/.test(x.getAttribute('action') || ''));
    const fd = new FormData(f), changed = [];
    for (const k of ['timeopen', 'timeclose']) {
      if (fd.get(k + '[enabled]') !== '1') continue;
      const t = new Date(+fd.get(k + '[year]'), fd.get(k + '[month]') - 1, +fd.get(k + '[day]'), +fd.get(k + '[hour]'), +fd.get(k + '[minute]'));
      t.setDate(t.getDate() + days);
      fd.set(k + '[year]', t.getFullYear()); fd.set(k + '[month]', t.getMonth() + 1); fd.set(k + '[day]', t.getDate());
      changed.push(k);
    }
    if (!changed.length) return [];
    fd.delete('cancel'); fd.delete('submitbutton'); fd.set('submitbutton2', 'Save and return to course');
    const back = parse(await (await fetch('/course/modedit.php', {method: 'POST', body: fd})).text());
    const err = [...back.querySelectorAll('.error, .invalid-feedback')].map(e => e.innerText.trim()).filter(Boolean);
    if (err.length) throw new Error('dates: ' + err.join('; '));
    return changed;
  };

  window.publishLti = async (courseid, cmName) => {
    const toolRow = async () => [...parse(await (await fetch('/enrol/lti/index.php?courseid=' + courseid)).text()).querySelectorAll('table tbody tr')]
      .find(tr => tr.cells[0] && tr.cells[0].innerText.trim().replace(/^[^:]+:\s*/, '') === cmName);
    let row = await toolRow();
    if (!row) {
      const f = [...parse(await (await fetch(`/enrol/editinstance.php?type=lti&courseid=${courseid}`)).text()).querySelectorAll('form')]
        .find(x => /editinstance/.test(x.getAttribute('action') || ''));
      const opt = [...f.elements['contextid'].options].filter(o => o.text.trim() === cmName);
      if (opt.length !== 1) throw new Error(`${opt.length} activities called "${cmName}" in course ${courseid}`);
      const fd = new FormData(f); fd.set('contextid', opt[0].value); fd.set('ltiversion', 'LTI-1p3'); fd.delete('cancel');
      await fetch('/enrol/editinstance.php', {method: 'POST', body: fd});
      row = await toolRow();
    }
    const uuid = row && (row.innerHTML.match(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/) || [])[0];
    if (!uuid) throw new Error('published, but could not read the tool id');
    return {tool: row.cells[0].innerText.trim(), uuid};
  };

  // The whole job for one quiz. Safe to re-run: an existing 2027 copy with the same name is reused, not copied again.
  window.prepareQuiz = async (target, source, cmid, days = 364) => {
    const before = await quizSettings(cmid), name = before.name;
    let st = await state(target), cm = st.cm.find(m => m.module === 'quiz' && m.name === name);
    const did = [];
    if (!cm) {
      await importActivities(target, source, [cmid], true);
      st = await state(target); cm = st.cm.find(m => m.module === 'quiz' && m.name === name);
      if (!cm) throw new Error('import finished but the quiz is not in course ' + target);
      did.push('copied');
      await call('core_courseformat_update_course', {action: 'cm_hide', courseid: target, ids: [String(cm.id)]});
      did.push('hidden');
      if ((await shiftQuizDates(cm.id, days)).length) did.push(`dates +${days} days`);
    }
    const lti = await publishLti(target, name); did.push('published');
    const after = await quizSettings(cm.id);
    const lost = Object.keys(before).filter(k => !['timeopen', 'timeclose'].includes(k) && before[k] !== after[k])
      .map(k => `${k}: ${before[k]} -> ${after[k]}`);
    return {name, cmid2026: cmid, cmid2027: cm.id, did, uuid: lti.uuid, tool: lti.tool,
      marks: +after.grade, attempts: after.attempts, timelimitMin: after['timelimit[number]'] && after['timelimit[timeunit]'] == 60 ? +after['timelimit[number]'] : after['timelimit[number]'],
      opens: after.timeopen, closes: after.timeclose, gradeCategory2026: before.gradecat, password: after.password,
      questions: after.questions, restrictions: after.availabilityconditionsjson || 'none', lost};
  };
})();
