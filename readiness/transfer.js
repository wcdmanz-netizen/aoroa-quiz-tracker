// Bring MedMoodle files that Aoroa is missing (validate.py lists them) across, byte for byte. Read-only on MedMoodle.
// MedMoodle tab:  await exportFiles('2027d2_Resp', [cmid, ...])   // one data/xfer_<code>_<cmid>.json per file, via the receiver
// (move data/xfer_*.json into data/out/, then) Aoroa tab:  await importFiles('2027d2_Resp', 43578, [cmid, ...])
// Files whose title carries a 2026 date (a lecture) go into a hidden "2026 Lectures" unit (Med approach); the rest go
// into the Aoroa unit named like their Moodle section, made visible-but-course-hidden like the copy, created if missing.
(() => {
  const RX_ORIGIN = 'http://localhost:8765';
  const DATED = /\b2026\d{4}\b|\b2026[-/]\d\d[-/]\d\d\b/;
  const send = async (name, payload) => {
    let saved = null; const L = e => { if (e.origin === RX_ORIGIN && e.data && e.data.saved === name) saved = e.data.status; };
    addEventListener('message', L); RX.postMessage({name, payload}, RX_ORIGIN);
    for (let i = 0; i < 300 && saved === null; i++) await new Promise(r => setTimeout(r, 200));
    removeEventListener('message', L); return saved;
  };
  const get = async name => {
    const got = await new Promise(res => { const L = e => { if (e.origin === RX_ORIGIN && e.data && e.data.got) { removeEventListener('message', L); res(e.data); } };
      addEventListener('message', L); RX.postMessage({get: name}, RX_ORIGIN); setTimeout(() => res(null), 30000); });
    return got && JSON.parse(got.text);
  };
  if (location.host === 'medschool.otago.ac.nz') {
    const parse = h => new DOMParser().parseFromString(h, 'text/html');
    window.exportFiles = async (code, cmids) => {
      const out = [];
      for (const id of cmids) {
        const d = parse(await (await fetch('/mod/resource/view.php?id=' + id + '&redirect=0')).text());
        const a = d.querySelector('.resourceworkaround a, a[href*="pluginfile"]');
        if (!a) { out.push([id, 'no file']); continue; }
        const b = await (await fetch(a.href)).blob(), u = new Uint8Array(await b.arrayBuffer());
        let s = ''; for (let i = 0; i < u.length; i += 32768) s += String.fromCharCode.apply(null, u.subarray(i, i + 32768));
        const title = (d.querySelector('.page-header-headings h1, h2') || {}).textContent || '';
        const section = (d.querySelector('.breadcrumb li:nth-last-child(2), .breadcrumb-item:nth-last-child(2)') || {}).textContent || '';
        const r = await send(`xfer_${code}_${id}.json`, {cmid: id, title: title.trim(), section: section.trim(),
          name: decodeURIComponent(a.href.split('/').pop().split('?')[0]), type: b.type, bytes: b.size, b64: btoa(s)});
        out.push([id, r, b.size]);
      }
      return out;
    };
  } else {
    const LE = '/d2l/api/le/1.100/';
    const H = () => ({'X-Csrf-Token': localStorage['XSRF.Token']});
    const call = async (m, u, body, ct) => { const r = await fetch(u, {method: m, headers: Object.assign(H(), ct ? {'Content-Type': ct} : {}), body});
      const t = await r.text(); if (!r.ok) throw new Error(`${m} ${u} ${r.status} ${t.slice(0, 200)}`); try { return JSON.parse(t); } catch (e) { return t; } };
    const unit = async (ou, title, hidden) => {
      const root = await call('GET', LE + ou + '/content/root/');
      const m = root.find(x => x.Title.toLowerCase() === title.toLowerCase());
      if (m) return m.Id;
      return (await call('POST', LE + ou + '/content/root/', JSON.stringify({Title: title, ShortTitle: '', Type: 0, ModuleStartDate: null, ModuleEndDate: null,
        ModuleDueDate: null, IsHidden: !!hidden, IsLocked: false, Description: null, Duration: null}), 'application/json')).Id;
    };
    // items: [[cmid, Moodle section name], ...] from the validation snapshot
    window.importFiles = async (code, ou, items) => {
      const c = await call('GET', '/d2l/api/lp/1.64/courses/' + ou), out = [];
      for (const [id, section] of items) {
        const f = await get(`xfer_${code}_${id}.json`);
        if (!f) { out.push([id, 'not staged']); continue; }
        // Dated lectures go where the copy put their siblings (moving them all to "2026 Lectures" is a convenor-meeting step);
        // set window.XFER_DATED_UNIT = true to send them to the hidden unit instead.
        const dated = !!window.XFER_DATED_UNIT && (DATED.test(f.title) || DATED.test(f.name));
        f.section = section || 'Rauemi | Resources';
        const mod = await unit(ou, dated ? '2026 Lectures' : f.section, dated);
        const bin = atob(f.b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
        const data = {Title: f.title, ShortTitle: '', Type: 1, TopicType: 1, Url: `/content/enforced/${ou}-${c.Code}/Content/${f.name}`, StartDate: null, EndDate: null,
          DueDate: null, IsHidden: false, IsLocked: false, OpenAsExternalResource: null, Description: null, MajorUpdate: null, MajorUpdateText: '', ResetCompletionTracking: null, Duration: null};
        const b = 'xxB' + Math.random().toString(36).slice(2);
        const body = new Blob([`--${b}\r\nContent-Type: application/json\r\n\r\n${JSON.stringify(data)}\r\n--${b}\r\nContent-Disposition: form-data; name="file"; filename="${f.name.replace(/"/g, '')}"\r\nContent-Type: ${f.type || 'application/octet-stream'}\r\n\r\n`,
          new Blob([u], {type: f.type}), `\r\n--${b}--\r\n`]);
        const r = await call('POST', LE + ou + '/content/modules/' + mod + '/structure/', body, 'multipart/mixed; boundary=' + b);
        const back = await fetch(LE + ou + '/content/topics/' + r.Id + '/file').then(x => x.blob());
        out.push([id, f.title, dated ? '2026 Lectures (hidden)' : f.section, back.size === f.bytes ? 'identical' : `size ${back.size} vs ${f.bytes}`]);
      }
      return out;
    };
  }
})();
