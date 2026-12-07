// MedMoodle collector (read-only). Paste into the console of a signed-in https://medschool.otago.ac.nz tab
// while `python receiver.py` runs. Click the yellow button when it appears, then run `await collect()`.
// Saves data/moodle_courses.json, data/moodle_state.json, data/moodle_lti.json.
(() => {
  const RX_ORIGIN = 'http://localhost:8765';
  window.RXSAVED = {};
  addEventListener('message', e => {
    if (e.origin !== RX_ORIGIN) return;
    if (e.data.saved) RXSAVED[e.data.saved] = e.data.status;
  });
  // Chrome blocks a site from calling localhost directly; a popup on localhost receives the data instead.
  const b = Object.assign(document.createElement('button'), {textContent: 'OPEN RECEIVER'});
  b.style.cssText = 'position:fixed;top:120px;left:300px;z-index:99999;padding:20px;font-size:20px;background:#fc0';
  b.onclick = () => { window.RX = window.open(RX_ORIGIN + '/recv.html', 'rx', 'width=400,height=300'); };
  document.body.appendChild(b);

  const send = async (name, payload) => {
    delete RXSAVED[name];
    RX.postMessage({name, payload}, RX_ORIGIN);
    for (let i = 0; i < 150 && !(name in RXSAVED); i++) await new Promise(r => setTimeout(r, 200));
    return RXSAVED[name];
  };
  const call = async (methodname, args) => {
    const r = await fetch(`/lib/ajax/service.php?sesskey=${M.cfg.sesskey}&info=${methodname}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify([{index: 0, methodname, args}])}).then(r => r.json());
    if (r[0].error) throw new Error(r[0].exception && r[0].exception.message);
    return r[0].data;
  };
  const pool = async (items, n, fn) => { let i = 0; await Promise.all(Array.from({length: n}, async () => { while (i < items.length) await fn(items[i++]); })); };

  window.collect = async (years = ['2027', '2026']) => {
    const courses = new Map();
    for (const q of years)
      for (let p = 0; p < 20; p++) {
        const a = await call('core_course_search_courses', {criterianame: 'search', criteriavalue: q, page: p, perpage: 100});
        a.courses.forEach(c => courses.set(c.id, {id: c.id, shortname: c.shortname, fullname: c.fullname, category: c.categoryname, startdate: c.startdate, visible: c.visible}));
        if (!a.courses.length || (p + 1) * 100 >= a.total) break;
      }
    const list = [...courses.values()].filter(c => /^20\d\d/.test(c.shortname) && years.some(y => c.shortname.startsWith(y)));
    const state = {}, lti = {}, tools = {};
    await pool(list, 6, async c => {
      try {
        const st = JSON.parse(await call('core_courseformat_get_state', {courseid: c.id}));
        state[c.id] = {
          sections: st.section.map(x => ({id: x.id, title: x.title, visible: x.visible, n: x.cmlist.length})),
          cms: st.cm.map(m => ({id: m.id, name: m.name, mod: m.module, vis: m.visible, sec: m.sectionid, stealth: m.stealth}))};
      } catch (e) { state[c.id] = {err: String(e)}; }
    });
    // Activities published as LTI tools (what Aoroa links to), from the course's "Published as LTI tools" page.
    await pool(list.filter(c => c.shortname.startsWith(years[0])), 6, async c => {
      const d = new DOMParser().parseFromString(await fetch('/enrol/lti/index.php?courseid=' + c.id).then(r => r.text()), 'text/html');
      const rows = [...d.querySelectorAll('table tbody tr')];
      lti[c.id] = rows.map(r => r.cells[0] && r.cells[0].innerText.trim()).filter(Boolean);
      // LTI 1.3 tool id (custom property "id"): what an Aoroa link to this activity needs.
      tools[c.id] = Object.fromEntries(rows.map(r => [r.cells[0] && r.cells[0].innerText.trim(),
        (r.innerHTML.match(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/) || [])[0]]).filter(x => x[0] && x[1]));
    });
    return [await send('moodle_courses.json', list), await send('moodle_state.json', state), await send('moodle_lti.json', lti),
            await send('moodle_lti_tools.json', tools)];
  };
})();
