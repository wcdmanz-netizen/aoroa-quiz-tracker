// Build a Brightspace course straight from a MedMoodle course (used on otagotest.brightspace.com). Read-only on MedMoodle.
// MedMoodle tab:  await m2bExport('2027d2_Resp', 3108)        // writes data/out/m2b_<code>.json + one m2b_<code>_<cmid>.json per item
// Test tab:       await m2bImport('2027d2_Resp', 17637)       // rebuilds it; returns a per-item log
//                 await m2bWipe(17637)                        // removes what m2bImport built (only units it created)
// Sections → units; files → file topics (byte-checked); folders → sub-units of files; labels and pages → HTML pages;
// URLs → links; assignments → assignment folders with grade items; quizzes → hidden placeholders (quizzes stay in MedMoodle).
// Dates move on DAYS. Hidden in Moodle → hidden here.
(() => {
  const RX_ORIGIN = 'http://localhost:8765', DAYS = 364, MAXFILE = 250e6;
  const send = async (name, payload) => {
    let saved = null; const L = e => { if (e.origin === RX_ORIGIN && e.data && e.data.saved === name) saved = e.data.status; };
    addEventListener('message', L); RX.postMessage({name, payload}, RX_ORIGIN);
    for (let i = 0; i < 600 && saved === null; i++) await new Promise(r => setTimeout(r, 200));
    removeEventListener('message', L); return saved;
  };
  const get = async name => {
    const got = await new Promise(res => { const L = e => { if (e.origin === RX_ORIGIN && e.data && e.data.got === name) { removeEventListener('message', L); res(e.data); } };
      addEventListener('message', L); RX.postMessage({get: name}, RX_ORIGIN); setTimeout(() => res(null), 120000); });
    return got && got.status === 200 ? JSON.parse(got.text) : null;
  };
  const b64 = async blob => { const u = new Uint8Array(await blob.arrayBuffer()); let s = ''; for (let i = 0; i < u.length; i += 32768) s += String.fromCharCode.apply(null, u.subarray(i, i + 32768)); return btoa(s); };
  const shift = iso => iso ? new Date(new Date(iso).getTime() + DAYS * 864e5).toISOString() : null;

  if (location.host === 'medschool.otago.ac.nz') {
    const call = async (methodname, args) => {
      const r = await fetch(`/lib/ajax/service.php?sesskey=${M.cfg.sesskey}&info=${methodname}`, {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify([{index: 0, methodname, args}])}).then(r => r.json());
      if (r[0].error) throw new Error(methodname + ': ' + JSON.stringify(r[0].exception)); return r[0].data;
    };
    const parse = h => new DOMParser().parseFromString(h, 'text/html');
    const page = async u => parse(await (await fetch(u)).text());
    // Inline Moodle-hosted images as data: URIs so the HTML stands alone in Brightspace.
    const inline = async html => {
      const d = parse('<div id=x>' + (html || '') + '</div>'), x = d.getElementById('x');
      for (const img of x.querySelectorAll('img[src*="pluginfile.php"]')) {
        try { const b = await (await fetch(img.src)).blob(); if (b.size < 3e6) img.src = 'data:' + b.type + ';base64,' + await b64(b); } catch (e) {}
      }
      x.querySelectorAll('script').forEach(s => s.remove());
      return x.innerHTML;
    };
    const fileOf = async a => { const b = await (await fetch(a.href)).blob();
      return {fname: decodeURIComponent(a.href.split('/').pop().split('?')[0]), mime: b.type, bytes: b.size, b64: b.size <= MAXFILE ? await b64(b) : null}; };
    window.m2bExport = async (code, courseid) => {
      const st = JSON.parse(await call('core_courseformat_get_state', {courseid}));
      const view = await page('/course/view.php?id=' + courseid);
      const cmById = Object.fromEntries(st.cm.map(m => [String(m.id), m]));
      const sections = [], log = [];
      for (const s of st.section) {
        const el = view.querySelector(`[data-for="section"][data-id="${s.id}"] .summarytext, #section-${s.number ?? s.section} .summarytext`);
        const ids = (s.cmlist || st.cm.filter(m => m.sectionid == s.id).map(m => m.id)).map(String);
        sections.push({id: s.id, title: s.title, visible: s.visible !== false, summary: el ? await inline(el.innerHTML) : '', cms: ids});
      }
      for (const id of sections.flatMap(s => s.cms)) {
        const m = cmById[id]; if (!m) continue;
        const it = {cmid: id, module: m.module, name: m.name, visible: !!m.visible};
        try {
          if (m.module === 'resource') {
            const resp = await fetch('/mod/resource/view.php?id=' + id + '&redirect=0');
            if (!/text\/html/.test(resp.headers.get('content-type') || '')) {   // Moodle sends some files straight back
              const b = await resp.blob(), cd = resp.headers.get('content-disposition') || '';
              const fn = (cd.match(/filename\*?=(?:UTF-8'')?"?([^";]+)/i) || [])[1] || resp.url.split('/').pop().split('?')[0] || ('file_' + id);
              it.files = [{fname: decodeURIComponent(fn), mime: b.type, bytes: b.size, b64: b.size <= MAXFILE ? await b64(b) : null}];
            } else {
              const d = parse(await resp.text()), a = d.querySelector('.resourceworkaround a, a[href*="pluginfile"]');
              if (a) it.files = [await fileOf(a)];
            }
          } else if (m.module === 'folder') {
            const d = await page('/mod/folder/view.php?id=' + id), seen = new Set(); it.files = [];
            for (const a of d.querySelectorAll('a[href*="pluginfile.php"]')) { const k = a.href.split('?')[0]; if (seen.has(k)) continue; seen.add(k); it.files.push(await fileOf(a)); }
          } else if (m.module === 'label') {
            const el = view.querySelector(`#module-${id} .activity-altcontent, #module-${id} .contentwithoutlink, #module-${id} .description`);
            it.html = el ? await inline(el.innerHTML) : '';
          } else if (m.module === 'page') {
            const d = await page('/mod/page/view.php?id=' + id), boxes = [...d.querySelectorAll('#region-main .generalbox, [role=main] .generalbox')];
            const box = boxes.sort((a, b) => b.innerHTML.length - a.innerHTML.length)[0];
            it.html = box ? await inline(box.innerHTML) : '';
          } else if (m.module === 'url') {
            const d = await page('/mod/url/view.php?id=' + id + '&redirect=0'), a = d.querySelector('.urlworkaround a');
            it.url = a ? a.href : null;
          } else if (m.module === 'assign') {
            const f = [...(await page('/course/modedit.php?update=' + id)).querySelectorAll('form')].find(x => /modedit\.php/.test(x.getAttribute('action') || ''));
            if (f) { const fd = new FormData(f), dt = k => fd.get(k + '[enabled]') === '1' ? new Date(+fd.get(k + '[year]'), fd.get(k + '[month]') - 1, +fd.get(k + '[day]'), +fd.get(k + '[hour]'), +fd.get(k + '[minute]')).toISOString() : null;
              it.assign = {intro: await inline(String(fd.get('introeditor[text]') || '')), start: dt('allowsubmissionsfromdate'), due: dt('duedate'), cutoff: dt('cutoffdate'),
                gradetype: fd.get('grade[modgrade_type]') || 'point', grade: +(fd.get('grade[modgrade_point]') || fd.get('grade') || 0),
                availability: String(fd.get('availabilityconditionsjson') || '')}; }
          }
        } catch (e) { it.error = e.message.slice(0, 200); }
        const r = await send(`m2b_${code}_${id}.json`, it);
        log.push([id, m.module, r, (it.files || []).reduce((n, f) => n + f.bytes, 0)]);
      }
      await send(`m2b_${code}.json`, {code, courseid, at: new Date().toISOString(), sections: sections.map(s => ({...s, cms: s.cms.filter(i => cmById[i])}))});
      return log;
    };
    // Whole plan: stays at most two papers ahead of the test tab, so the PC's disk doesn't fill up.
    window.m2bExportAll = async plan => {
      window.M2BALL = [];
      for (let i = 0; i < plan.length; i++) {
        const [code, cid] = plan[i];
        if (await get(`m2b_${code}.json`)) { M2BALL.push([code, 'already exported']); continue; }
        if (i >= 2) for (let w = 0; w < 720 && !(await get(`m2b_result_${plan[i - 2][0]}.json`)); w++) await new Promise(r => setTimeout(r, 5000));
        try { const l = await m2bExport(code, cid); M2BALL.push([code, l.length + ' items']); } catch (e) { M2BALL.push([code, 'ERR ' + e.message.slice(0, 150)]); }
      }
      M2BALL.push('done'); return M2BALL;
    };
  } else {
    const LE = '/d2l/api/le/1.100/';
    const call = async (m, u, body, ct) => { const r = await fetch(u, {method: m, headers: Object.assign({'X-Csrf-Token': localStorage['XSRF.Token']}, ct ? {'Content-Type': ct} : {}), body});
      const t = await r.text(); if (!r.ok) throw new Error(`${m} ${u.replace(/\?.*/, '')} ${r.status} ${t.slice(0, 200)}`); try { return JSON.parse(t); } catch (e) { return t; } };
    const J = 'application/json';
    const modBody = (Title, html, hidden) => JSON.stringify({Title: Title.slice(0, 128) || 'Untitled', ShortTitle: '', Type: 0, ModuleStartDate: null, ModuleEndDate: null, ModuleDueDate: null,
      IsHidden: !!hidden, IsLocked: false, Description: html ? {Content: html, Type: 'Html'} : null, Duration: null});
    const topic = (Title, TopicType, Url, hidden) => ({Title: (Title || 'Untitled').slice(0, 128), ShortTitle: '', Type: 1, TopicType, Url, StartDate: null, EndDate: null, DueDate: null,
      IsHidden: !!hidden, IsLocked: false, OpenAsExternalResource: TopicType === 3 ? true : null, Description: null, MajorUpdate: null, MajorUpdateText: '', ResetCompletionTracking: null, Duration: null});
    const safe = s => s.replace(/[\\/:*?"<>|#%&{}$!'@`=+]+/g, '_').replace(/\s+/g, '_').slice(0, 100);
    const upload = async (ou, base, mod, title, fname, mime, bytes, hidden) => {
      const data = topic(title, 1, `${base}/${fname}`, hidden), b = 'xxB' + Math.random().toString(36).slice(2);
      const body = new Blob([`--${b}\r\nContent-Type: application/json\r\n\r\n${JSON.stringify(data)}\r\n--${b}\r\nContent-Disposition: form-data; name="file"; filename="${fname}"\r\nContent-Type: ${mime || 'application/octet-stream'}\r\n\r\n`,
        bytes, `\r\n--${b}--\r\n`]);
      return call('POST', LE + ou + '/content/modules/' + mod + '/structure/', body, 'multipart/mixed; boundary=' + b);
    };
    const bin = s => { const x = atob(s), u = new Uint8Array(x.length); for (let i = 0; i < x.length; i++) u[i] = x.charCodeAt(i); return u; };
    const htmlDoc = (title, body) => `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>${title.replace(/</g, '&lt;')}</title></head><body>${body}</body></html>`;
    window.m2bImport = async (code, ou) => {
      const man = await get(`m2b_${code}.json`); if (!man) throw new Error('no export for ' + code);
      const c = await call('GET', '/d2l/api/lp/1.64/courses/' + ou), base = (c.Path || `/content/enforced/${ou}-${c.Code}/`).replace(/\/$/, '') + '/m2b';
      const before = (await call('GET', LE + ou + '/content/root/')).map(m => m.Id);
      const log = [], made = JSON.parse(localStorage['m2b_made_' + ou] || '[]');
      const keep = () => { localStorage['m2b_made_' + ou] = JSON.stringify(made); };
      let n = 0;
      for (const s of man.sections) {
        if (!s.cms.length && !(s.summary || '').replace(/<[^>]*>|\s|&nbsp;/g, '')) continue;
        const title = s.title || `Section ${++n}`;
        const big = (s.summary || '').length > 15000;   // Brightspace caps unit descriptions: a long one becomes a page in the unit
        const unit = (await call('POST', LE + ou + '/content/root/', modBody(title, big ? null : s.summary, !s.visible), J)).Id; made.push(unit); keep();
        if (big) await upload(ou, base, unit, 'About ' + title, 's' + s.id + '_about.html', 'text/html', new Blob([htmlDoc('About ' + title, s.summary)], {type: 'text/html'}), !s.visible).catch(e => log.push({cmid: 's' + s.id, module: 'section summary', name: title, unit: title, result: 'error', detail: e.message.slice(0, 200)}));
        for (const id of s.cms) {
          const it = await get(`m2b_${code}_${id}.json`); if (!it) { log.push({cmid: id, result: 'not exported'}); continue; }
          const row = {cmid: id, module: it.module, name: it.name, unit: title, visible: it.visible};
          try {
            if ((it.module === 'resource' || it.module === 'folder') && it.files) {
              const target = it.module === 'folder' ? (await call('POST', LE + ou + '/content/modules/' + unit + '/structure/', modBody(it.name, null, !it.visible), J)).Id : unit;
              const res = [];
              for (const f of it.files) {
                if (!f.b64) { res.push('too large: ' + f.fname); continue; }
                const fname = id + '_' + safe(f.fname), t = await upload(ou, base, target, it.module === 'folder' ? f.fname : it.name, fname, f.mime, bin(f.b64), !it.visible);
                const back = await fetch(LE + ou + '/content/topics/' + t.Id + '/file').then(x => x.blob());
                res.push(back.size === f.bytes ? 'identical' : `size ${back.size} vs ${f.bytes}`);
              }
              row.result = !res.length ? 'skipped' : res.every(r => r === 'identical') ? 'replicated' : 'partial'; row.detail = res.length ? res.join(', ') : 'empty folder';
            } else if (it.module === 'label' || it.module === 'page') {
              const text = new DOMParser().parseFromString(it.html || '', 'text/html').body.textContent.replace(/\s+/g, ' ').trim();
              if (!text && !/<img|<iframe|<video/i.test(it.html || '')) { row.result = 'skipped'; row.detail = 'empty'; }
              else {
                const title = it.module === 'page' ? it.name : (text.slice(0, 80) || it.name || 'Information');
                await upload(ou, base, unit, title, id + '_' + safe(title.slice(0, 40)) + '.html', 'text/html', new Blob([htmlDoc(title, it.html)], {type: 'text/html'}), !it.visible);
                row.result = 'replicated'; row.detail = 'HTML page' + (/<iframe/i.test(it.html) ? ' (embeds: check they play)' : '');
              }
            } else if (it.module === 'url' && it.url) {
              await call('POST', LE + ou + '/content/modules/' + unit + '/structure/', JSON.stringify(topic(it.name, 3, it.url, !it.visible)), J);
              row.result = /medschool\.otago\.ac\.nz/.test(it.url) ? 'partial' : 'replicated'; row.detail = /medschool\.otago\.ac\.nz/.test(it.url) ? 'links back into MedMoodle' : 'link';
            } else if (it.module === 'assign' && it.assign) {
              const a = it.assign, f = {Name: it.name.slice(0, 128), CustomInstructions: {Content: a.intro || '', Type: 'Html'}, Availability: {StartDate: shift(a.start), EndDate: shift(a.cutoff)},
                GroupTypeId: null, DueDate: shift(a.due), DisplayInCalendar: !!(a.due || a.start || a.cutoff), NotificationEmail: null, IsHidden: !it.visible, Assessment: {ScoreDenominator: a.gradetype === 'point' && a.grade > 0 ? a.grade : null, Rubrics: []}};
              const folder = await call('POST', LE + ou + '/dropbox/folders/', JSON.stringify(f), J);
              const notes = [];
              if (a.gradetype === 'point' && a.grade) {
                const g = await call('POST', LE + ou + '/grades/', JSON.stringify({MaxPoints: a.grade, CanExceedMaxPoints: false, IsBonus: false, ExcludeFromFinalGradeCalculation: false,
                  GradeSchemeId: 0, Name: it.name.slice(0, 128), ShortName: it.name.slice(0, 128), GradeType: 'Numeric', CategoryId: 0, Description: {Content: '', Type: 'Text'},
                  AssociatedTool: null, IsHidden: false}), J);
                await call('PUT', LE + ou + '/dropbox/folders/' + folder.Id, JSON.stringify(Object.assign(f, {GradeItemId: g.Id})), J).catch(e => notes.push('grade link failed'));
              } else notes.push(a.gradetype === 'scale' ? 'Moodle graded on a scale: set the grade scheme' : 'not graded');
              await call('POST', LE + ou + '/content/modules/' + unit + '/structure/', JSON.stringify(topic(it.name, 3, `/d2l/common/dialogs/quickLink/quickLink.d2l?ou=${ou}&type=dropbox&rCode=${String(folder.ActivityId || '').split('/').pop()}`, !it.visible)), J);   // Brightspace's own assignment link: works for staff and students
              if (a.availability && a.availability !== '{"op":"&","c":[],"showc":[]}' && /"c":\[\{/.test(a.availability)) notes.push('Moodle restriction not recreated');
              row.result = notes.some(x => /restriction|scale|failed/.test(x)) ? 'partial' : 'replicated'; row.detail = ['assignment, dates +364'].concat(notes).join('; ');
            } else if (it.module === 'quiz') {
              await upload(ou, base, unit, it.name, id + '_quiz.html', 'text/html', new Blob([htmlDoc(it.name, `<p>This quiz runs in MedMoodle. The link goes here when the 2027 quiz is set up.</p>`)], {type: 'text/html'}), true);
              row.result = 'placeholder'; row.detail = 'quiz stays in MedMoodle (hidden placeholder)';
            } else if (it.module === 'subsection') { row.result = 'skipped'; row.detail = 'its items are built as their own unit';
            } else { row.result = 'not replicated'; row.detail = it.error || ('Moodle ' + it.module + ': no automatic equivalent yet'); }
          } catch (e) { row.result = 'error'; row.detail = / 413 /.test(e.message) ? 'file too large for the upload API: upload it by hand' : e.message.slice(0, 220); }
          log.push(row);
        }
      }
      const out = {code, ou, at: new Date().toISOString(), before: before.length, log};
      await send(`m2b_result_${code}.json`, out);
      return out;
    };
    window.m2bImportAll = async plan => {
      window.IMPALL = [];
      for (const [code] of plan) {
        try {
          if (await get(`m2b_result_${code}.json`)) { IMPALL.push([code, 'already built']); continue; }
          const ids = (await call('GET', '/d2l/api/lp/1.64/orgstructure/?orgUnitType=3&orgUnitCode=' + encodeURIComponent(code))).Items.map(i => +i.Identifier);
          if (ids.length !== 1) { IMPALL.push([code, 'test course not found']); await send(`m2b_result_${code}.json`, {code, skipped: 'test course not found'}); continue; }
          const toc = await call('GET', LE + ids[0] + '/content/toc'); let n = 0; const w = m => { n += (m.Topics || []).length; (m.Modules || []).forEach(w); }; (toc.Modules || []).forEach(w);
          if (n) { IMPALL.push([code, 'test course not empty: left alone']); await send(`m2b_result_${code}.json`, {code, skipped: 'test course not empty'}); continue; }
          let man = null; for (let t = 0; t < 720 && !(man = await get(`m2b_${code}.json`)); t++) await new Promise(r => setTimeout(r, 5000));
          if (!man) { IMPALL.push([code, 'export never arrived']); continue; }
          const r = await m2bImport(code, ids[0]);
          const c = {}; r.log.forEach(x => c[x.result] = (c[x.result] || 0) + 1); IMPALL.push([code, JSON.stringify(c)]);
        } catch (e) { IMPALL.push([code, 'ERR ' + e.message.slice(0, 150)]); await send(`m2b_result_${code}.json`, {code, error: e.message.slice(0, 300)}); }
      }
      IMPALL.push('done'); return IMPALL;
    };
    window.m2bWipe = async ou => {
      const made = JSON.parse(localStorage['m2b_made_' + ou] || '[]'), done = [];
      for (const id of made) { try { await call('DELETE', LE + ou + '/content/modules/' + id); done.push(id); } catch (e) {} }
      localStorage.removeItem('m2b_made_' + ou); return done.length;
    };
  }
})();
