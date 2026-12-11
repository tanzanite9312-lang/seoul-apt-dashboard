(() => {
  'use strict';
  const fmt = d3.format(',');
  const $ = (id) => document.getElementById(id);
  const KEYS = ['map', 'sort', 'high', 'bulk', 'deal', 'district', 'dong', 'complex', 'from', 'to', 'area_min', 'area_max', 'floor_min', 'floor_max', 'built_min', 'built_max', 'price_min', 'price_max'];
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const motion = () => window.matchMedia('(prefers-reduced-motion: no-preference)').matches;
  const byKo = (a, b) => a.localeCompare(b, 'ko');

  let SUMMARY = null;
  let state = {};
  const guCache = new Map();
  const DETAIL_KEYS = ['sort', 'high', 'bulk', 'district', 'complex', 'from', 'to', 'area_min', 'area_max', 'floor_min', 'floor_max', 'built_min', 'built_max', 'price_min', 'price_max'];
  const needsDetail = () => DETAIL_KEYS.some((k) => state[k] !== undefined);
  let GEO = null;
  const parseRow = (district, code) => (r) => {
    const area = +r.area_m2, price = +r.price_10k;
    return { date: r.contract_date, month: r.contract_date.slice(0, 7), district, code, dong: r.dong, complex: r.complex,
      area, floor: +r.floor, built: +r.built_year, price, deal: r.deal_type, bulk: r.bulk === '1', high: r.high === '1', ppy: Math.round(price / (area / 3.3058)) };
  };
  const loadGu = (d) => {
    if (!guCache.has(d.code)) {
      const p = d3.csv(`data/gu/${d.code}.csv`, parseRow(d.name, d.code));
      p.catch(() => guCache.delete(d.code));
      guCache.set(d.code, p);
    }
    return guCache.get(d.code);
  };
  const districtByName = (name) => SUMMARY.districts.find((d) => d.name === name);
  const drawn = {};

  // ---------- state <-> URL ----------
  const readUrl = () => {
    const q = new URLSearchParams(location.search);
    state = {};
    for (const k of KEYS) { const v = q.get(k); if (v !== null && v !== '') state[k] = v; }
  };
  const writeUrl = () => {
    const q = new URLSearchParams();
    for (const k of KEYS) if (state[k] !== undefined && state[k] !== '') q.set(k, state[k]);
    const s = q.toString();
    try { history.replaceState(null, '', s ? '?' + s : location.pathname); } catch (e) {}
  };
  const set = (patch) => {
    for (const [k, v] of Object.entries(patch)) { if (v === null || v === undefined || v === '') delete state[k]; else state[k] = String(v); }
    writeUrl();
    render();
  };

  // 아티팩트 사본에서는 주소 공유·파일 저장이 막혀 있어 버튼을 숨김
  if (window.SITE_HOST === 'artifact') ['copy-link', 'export'].forEach((id) => { $(id).hidden = true; });

  // ---------- theme ----------
  const themeBtn = $('theme-toggle');
  const currentTheme = () => document.documentElement.dataset.theme || 'light';
  const paintThemeBtn = () => { themeBtn.textContent = currentTheme() === 'dark' ? '☀️ 라이트' : '🌙 다크'; };
  themeBtn.addEventListener('click', () => {
    const t = currentTheme() === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem('theme', t); } catch (e) {}
    paintThemeBtn();
    render();
  });
  paintThemeBtn();

  // ---------- filtering ----------
  const num = (v) => (v === undefined || v === '' || !Number.isFinite(Number(v)) ? null : Number(v));
  const between = (v, lo, hi) => (lo === null || v >= lo) && (hi === null || v <= hi);
  const dealOk = (r) => (state.deal === 'all' ? true : state.deal === 'direct' ? r.deal === '직거래' : r.deal !== '직거래');
  const filtered = (ALL, p = state) => {
    let from = p.from || '', to = p.to || '';
    if (from && to && from > to) [from, to] = [to, from];
    const a0 = num(p.area_min), a1 = num(p.area_max), f0 = num(p.floor_min), f1 = num(p.floor_max);
    const b0 = num(p.built_min), b1 = num(p.built_max), p0 = num(p.price_min), p1 = num(p.price_max);
    return ALL.filter((r) => dealOk(r) && (p.bulk === '1' || !r.bulk) && (!p.district || r.district === p.district) && (!p.dong || r.dong === p.dong)
      && (!p.complex || r.complex === p.complex)
      && (!from || r.month >= from) && (!to || r.month <= to)
      && between(r.area, a0, a1) && between(r.floor, f0, f1) && between(r.built, b0, b1)
      && between(r.price / 10000, p0, p1));
  };
  const median = (rows, f) => d3.median(rows, f);
  const groupPpy = (rows, key) => d3.rollups(rows, (v) => ({ median_ppy: Math.round(median(v, (r) => r.ppy)), count: v.length }), key)
    .map(([name, v]) => ({ name, ...v }));

  // ---------- controls ----------
  const fillSelect = (sel, allLabel, names, current, label) => {
    sel.replaceChildren(new Option(allLabel, ''), ...names.map((n) => new Option(label ? label(n) : n, n)));
    sel.value = names.includes(current) ? current : '';
  };
  const monthLabel = (m) => m.slice(0, 4) + '년 ' + Number(m.slice(5, 7)) + '월';
  const renderControls = (inD) => {
    const districts = SUMMARY.districts.map((d) => d.name).sort(byKo);
    fillSelect($('f-district'), '전체', districts, state.district);
    $('f-deal').value = ['all', 'direct'].includes(state.deal) ? state.deal : '';
    $('f-bulk').value = state.bulk === '1' ? '1' : '';
    $('t-high').setAttribute('aria-pressed', String(state.high === '1'));
    fillSelect($('f-dong'), state.district ? '전체' : '구를 먼저 고르세요', Array.from(new Set(inD.map((r) => r.dong))).sort(byKo), state.dong);
    $('f-dong').disabled = !state.district;
    const inDong = inD.filter((r) => !state.dong || r.dong === state.dong);
    fillSelect($('f-complex'), state.district ? '전체' : '구를 먼저 고르세요', Array.from(new Set(inDong.map((r) => r.complex))).sort(byKo), state.complex);
    $('f-complex').disabled = !state.district;
    const months = SUMMARY.months;
    fillSelect($('f-from'), '처음부터', months, state.from, monthLabel);
    fillSelect($('f-to'), '마지막까지', months, state.to, monthLabel);
    document.querySelectorAll('input[data-k]').forEach((inp) => {
      if (document.activeElement === inp) return;
      inp.value = state[inp.dataset.k] ?? '';
    });
  };
  $('f-district').addEventListener('change', (e) => set({ district: e.target.value, dong: null, complex: null }));
  $('f-dong').addEventListener('change', (e) => set({ dong: e.target.value, complex: null }));
  $('f-complex').addEventListener('change', (e) => set({ complex: e.target.value }));
  $('f-from').addEventListener('change', (e) => set({ from: e.target.value }));
  $('f-to').addEventListener('change', (e) => set({ to: e.target.value }));
  $('f-deal').addEventListener('change', (e) => set({ deal: e.target.value }));
  $('f-bulk').addEventListener('change', (e) => set({ bulk: e.target.value }));
  $('t-high').addEventListener('click', () => set({ high: state.high === '1' ? null : '1' }));
  $('cp-close').addEventListener('click', () => set({ complex: null }));
  document.querySelectorAll('input[data-k]').forEach((inp) => inp.addEventListener('change', () => {
    const t = inp.value.trim();
    set({ [inp.dataset.k]: t === '' || !Number.isFinite(Number(t)) ? null : Number(t) });
  }));
  $('reset').addEventListener('click', () => { state = {}; writeUrl(); render(); });

  const flash = (text) => { const m = $('msg'); m.textContent = text; m.hidden = false; clearTimeout(flash.t); flash.t = setTimeout(() => { m.hidden = true; }, 2500); };
  $('copy-link').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(location.href); flash('지금 조건이 담긴 링크를 복사했어요.'); }
    catch (e) { flash('복사하지 못했어요. 주소창의 링크를 그대로 공유하세요.'); }
  });
  $('export').addEventListener('click', async () => {
    flash('내보낼 거래를 준비하는 중…');
    const rows = filtered(await detailRows()).sort((a, b) => b.date.localeCompare(a.date));
    const esc = (v) => { const t = String(v ?? ''); return /[",\r\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t; };
    const head = ['계약일', '구', '법정동', '단지명', '전용면적(㎡)', '층', '건축년도', '거래금액(만원)', '전용3.3㎡당(만원)'];
    const lines = [head].concat(rows.map((r) => [r.date, r.district, r.dong, r.complex, r.area, r.floor, r.built, r.price, r.ppy])).map((a) => a.map(esc).join(','));
    const blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `seoul_apt_trades_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    flash(`${fmt(rows.length)}건을 CSV로 저장했어요.`);
  });

  // ---------- tooltip ----------
  const tip = $('tip');
  const showTip = (ev, title, body) => {
    tip.replaceChildren();
    const b = document.createElement('b'); b.textContent = title;
    const s = document.createElement('span'); s.textContent = body;
    tip.append(b, document.createElement('br'), s);
    tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.min(window.innerWidth - w - 8, Math.max(8, ev.clientX - w / 2)) + 'px';
    tip.style.top = Math.max(8, ev.clientY - h - 14) + 'px';
  };
  const hideTip = () => { tip.hidden = true; };

  // ---------- charts ----------
  const empty = (el, text) => { el.replaceChildren(); const p = document.createElement('p'); p.className = 'empty'; p.textContent = text; el.append(p); };
  const gradient = (svg, id, c0, c1, vertical) => {
    const g = svg.append('defs').append('linearGradient').attr('id', id)
      .attr('x1', 0).attr('y1', 0).attr('x2', vertical ? 0 : 1).attr('y2', vertical ? 1 : 0);
    g.append('stop').attr('offset', '0%').attr('stop-color', c0).attr('stop-opacity', vertical ? 0.3 : 1);
    g.append('stop').attr('offset', '100%').attr('stop-color', c1).attr('stop-opacity', vertical ? 0 : 1);
    return `url(#${id})`;
  };

  const drawTrend = (data) => {
    const el = $('trend');
    if (!data.length) return empty(el, '조건에 맞는 거래가 없어요.');
    el.replaceChildren();
    const accent = css('--accent');
    const W = Math.max(280, el.clientWidth), H = 260, m = { t: 14, r: 14, b: 28, l: 56 };
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', '분기별 전용 3.3㎡당 중위 거래가 추이(만원)');
    const x = d3.scalePoint(data.map((d) => d.quarter), [m.l, W - m.r]).padding(0.4);
    const lo = d3.min(data, (d) => d.median_ppy), hi = d3.max(data, (d) => d.median_ppy);
    const y = d3.scaleLinear([lo * 0.9, hi * 1.05], [H - m.b, m.t]).nice();
    svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat(fmt)).call((g) => g.select('.domain').remove());
    const every = Math.ceil(data.length / Math.max(1, Math.floor((W - m.l - m.r) / 44)));
    svg.append('g').attr('transform', `translate(0,${H - m.b})`)
      .call(d3.axisBottom(x).tickSize(0).tickPadding(8).tickValues(x.domain().filter((_, i) => i % every === 0)).tickFormat(qTick));
    svg.append('path').datum(data).attr('fill', gradient(svg, 'g-area', accent, accent, true))
      .attr('d', d3.area((d) => x(d.quarter), H - m.b, (d) => y(d.median_ppy)));
    const line = svg.append('path').datum(data).attr('fill', 'none').attr('stroke', accent).attr('stroke-width', 2.5).attr('stroke-linejoin', 'round')
      .attr('d', d3.line((d) => x(d.quarter), (d) => y(d.median_ppy)));
    if (!drawn.trend && motion()) {
      const len = line.node().getTotalLength();
      line.attr('stroke-dasharray', `${len} ${len}`).attr('stroke-dashoffset', len).transition().duration(900).attr('stroke-dashoffset', 0);
    }
    drawn.trend = true;
    const dots = svg.append('g').selectAll('circle').data(data).join('circle')
      .attr('cx', (d) => x(d.quarter)).attr('cy', (d) => y(d.median_ppy)).attr('r', 3.5)
      .attr('fill', css('--panel')).attr('stroke', accent).attr('stroke-width', 2);
    const step = x.step();
    svg.append('g').selectAll('rect').data(data).join('rect')
      .attr('x', (d) => x(d.quarter) - step / 2).attr('width', step).attr('y', m.t).attr('height', H - m.t - m.b).attr('fill', 'transparent')
      .on('pointerenter pointermove', (ev, d) => { dots.attr('r', (o) => (o === d ? 6 : 3.5)); showTip(ev, d.quarter, `${fmt(d.median_ppy)}만원 · ${fmt(d.count)}건`); })
      .on('pointerleave', () => { dots.attr('r', 3.5); hideTip(); });
  };

  const drawBars = (el, key, data, aria, onPick) => {
    if (!data.length) return false;
    const first = !drawn[key];
    drawn[key] = true;
    el.replaceChildren();
    const W = Math.max(280, el.clientWidth), row = 28, m = { t: 4, r: 112, b: 4, l: 4 };
    const H = data.length * row + m.t + m.b;
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', aria);
    const labels = svg.append('g').selectAll('text').data(data).join('text')
      .attr('x', m.l).attr('y', (d, i) => m.t + i * row + row / 2).attr('dy', '0.35em').text((d) => d.name);
    const maxLw = W * 0.42;
    let lw = 0;
    labels.each(function (d) {
      if (this.getComputedTextLength() > maxLw) {
        const full = d.name;
        let n = full.length;
        while (n > 1 && this.getComputedTextLength() > maxLw) { n -= 1; this.textContent = full.slice(0, n) + '…'; }
        d.full = d.full || full;
      }
      lw = Math.max(lw, this.getComputedTextLength());
    });
    const x0 = m.l + lw + 10;
    const x = d3.scaleLinear([0, d3.max(data, (d) => d.median_ppy)], [x0, Math.max(x0 + 40, W - m.r)]);
    const bh = row - 12;
    svg.append('g').selectAll('rect').data(data).join('rect').attr('class', 'track')
      .attr('x', x0).attr('y', (d, i) => m.t + i * row + 6).attr('height', bh).attr('width', Math.max(1, x.range()[1] - x0)).attr('rx', bh / 2);
    const fill = gradient(svg, 'g-' + key, css('--accent2'), css('--accent'), false);
    const wOf = (d) => Math.max(bh, x(d.median_ppy) - x0);
    const bars = svg.append('g').selectAll('rect').data(data).join('rect')
      .attr('x', x0).attr('y', (d, i) => m.t + i * row + 6).attr('height', bh).attr('rx', bh / 2).attr('fill', fill);
    if (first && motion()) bars.attr('width', 0).transition().duration(650).delay((d, i) => i * 22).attr('width', wOf);
    else bars.attr('width', wOf);
    svg.append('g').selectAll('text').data(data).join('text').attr('class', 'val')
      .attr('x', x.range()[1] + 8).attr('y', (d, i) => m.t + i * row + row / 2).attr('dy', '0.35em')
      .text((d) => `${fmt(d.median_ppy)} (${fmt(d.count)})`);
    svg.append('g').selectAll('rect').data(data).join('rect').attr('class', 'hit')
      .attr('x', 0).attr('width', W).attr('y', (d, i) => m.t + i * row).attr('height', row)
      .on('click', (ev, d) => { hideTip(); onPick(d); })
      .on('pointerenter pointermove', (ev, d) => showTip(ev, d.full || d.name, `3.3㎡당 ${fmt(d.median_ppy)}만원 · ${fmt(d.count)}건`))
      .on('pointerleave', hideTip);
    return true;
  };

  const drawRegion = (data, level) => {
    const el = $('region');
    $('region-title').textContent = (level === 'dong' ? state.district + ' 법정동별' : '구별') + ' 전용 3.3㎡당 중위 거래가';
    if (!drawBars(el, 'region', data, '지역별 전용 3.3㎡당 중위 거래가 막대 차트', (d) => {
      if (level === 'district') set({ district: d.name, dong: null, complex: null }); else set({ dong: d.name, complex: null });
    })) empty(el, '조건에 맞는 거래가 없어요.');
  };

  const drawComplex = (list) => {
    const el = $('complex');
    const data = list.map((d) => ({ ...d, name: state.district ? d.complex : d.complex + ' · ' + d.district }));
    if (!drawBars(el, 'complex', data, '단지별 전용 3.3㎡당 중위 거래가 막대 차트', (d) => set({ district: d.district, dong: null, complex: d.complex }))) {
      empty(el, '조건에 맞는 거래가 3건 이상인 단지가 없어요.');
    }
  };

  // ---------- same-complex index (scripts/build_data.py 와 같은 계산) ----------
  const partialQuarter = () => {
    if (!SUMMARY) return null;
    const mm = Number(SUMMARY.end.slice(5, 7));
    return mm % 3 === 0 ? null : quarterOf(SUMMARY.end + '-01');
  };
  const qTick = (q) => q.slice(2, 4) + q.slice(5) + (q === partialQuarter() ? '*' : '');
  const quarterOf = (d) => d.slice(0, 4) + ' Q' + (Math.floor((Number(d.slice(5, 7)) - 1) / 3) + 1);
  const sameComplexIndex = (rows) => {
    const groups = d3.rollup(rows, (v) => ({ m: median(v, (r) => r.ppy), n: v.length }), (r) => quarterOf(r.date), (r) => r.district + '|' + r.complex + '|' + Math.round(r.area));
    const qmed = d3.rollup(rows, (v) => median(v, (r) => r.ppy), (r) => quarterOf(r.date));
    const qs = Array.from(groups.keys()).sort();
    const out = [];
    let level = 100, base = null;
    for (const q of qs) {
      const median_idx = Math.round(qmed.get(q) / qmed.get(qs[0]) * 1000) / 10;
      if (base === null) { out.push({ quarter: q, index: 100, median_idx, pairs: null }); base = q; continue; }
      const A = groups.get(base), pairs = [];
      for (const [k, b] of groups.get(q)) { const a = A.get(k); if (a) pairs.push([Math.log(b.m / a.m), Math.min(a.n, b.n)]); }
      if (!pairs.length) { out.push({ quarter: q, index: null, median_idx, pairs: 0 }); continue; }
      pairs.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
      const total = d3.sum(pairs, (p) => p[1]);
      let cum = 0, link = 0;
      for (const [v, w] of pairs) { cum += w; if (cum * 2 >= total) { link = v; break; } }
      level *= Math.exp(link);
      out.push({ quarter: q, index: Math.round(level * 10) / 10, median_idx, pairs: pairs.length });
      base = q;
    }
    return out;
  };

  const drawIndex = (data) => {
    const el = $('index-chart');
    $('index-base').textContent = data.length ? `(${data[0].quarter.replace(' ', '')} = 100)` : '';
    const pts = data.filter((d) => d.index != null);
    if (pts.length < 2) return empty(el, '비교할 같은 단지·평형 거래가 부족해요. 조건을 넓혀 보세요.');
    el.replaceChildren();
    const accent = css('--accent'), muted = css('--muted');
    const W = Math.max(280, el.clientWidth), H = 300, m = { t: 16, r: 56, b: 28, l: 44 };
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img')
      .attr('aria-label', '동일 단지·평형 가격지수와 단순 중위가 지수의 분기별 추이');
    const x = d3.scalePoint(data.map((d) => d.quarter), [m.l, W - m.r]).padding(0.3);
    const vals = data.flatMap((d) => [d.index, d.median_idx]).filter((v) => v != null);
    const y = d3.scaleLinear([d3.min(vals) - 3, d3.max(vals) + 3], [H - m.b, m.t]).nice();
    svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r))).call((g) => g.select('.domain').remove());
    svg.append('line').attr('x1', m.l).attr('x2', W - m.r).attr('y1', y(100)).attr('y2', y(100)).attr('stroke', muted).attr('stroke-opacity', 0.5);
    const every = Math.ceil(data.length / Math.max(1, Math.floor((W - m.l - m.r) / 44)));
    svg.append('g').attr('transform', `translate(0,${H - m.b})`)
      .call(d3.axisBottom(x).tickSize(0).tickPadding(8).tickValues(x.domain().filter((_, i) => i % every === 0)).tickFormat(qTick));
    svg.append('path').datum(data).attr('fill', 'none').attr('stroke', muted).attr('stroke-width', 1.6).attr('stroke-dasharray', '4 4')
      .attr('d', d3.line((d) => x(d.quarter), (d) => y(d.median_idx)));
    svg.append('path').datum(data).attr('fill', gradient(svg, 'g-index', accent, accent, true))
      .attr('d', d3.area((d) => x(d.quarter), H - m.b, (d) => y(d.index)).defined((d) => d.index != null));
    svg.append('path').datum(data).attr('fill', 'none').attr('stroke', accent).attr('stroke-width', 2.8).attr('stroke-linejoin', 'round')
      .attr('d', d3.line((d) => x(d.quarter), (d) => y(d.index)).defined((d) => d.index != null));
    const last = pts[pts.length - 1];
    svg.append('text').attr('class', 'val').attr('x', x(last.quarter) + 8).attr('y', y(last.index)).attr('dy', '0.35em').text(last.index.toFixed(1));
    const lastM = data[data.length - 1];
    svg.append('text').attr('x', x(lastM.quarter) + 8).attr('y', y(lastM.median_idx)).attr('dy', '0.35em').text(lastM.median_idx.toFixed(1));
    const dots = svg.append('g').selectAll('circle').data(pts).join('circle')
      .attr('cx', (d) => x(d.quarter)).attr('cy', (d) => y(d.index)).attr('r', 3.5).attr('fill', css('--panel')).attr('stroke', accent).attr('stroke-width', 2);
    const step = x.step();
    svg.append('g').selectAll('rect').data(data).join('rect')
      .attr('x', (d) => x(d.quarter) - step / 2).attr('width', step).attr('y', m.t).attr('height', H - m.t - m.b).attr('fill', 'transparent')
      .on('pointerenter pointermove', (ev, d) => {
        dots.attr('r', (o) => (o === d ? 6 : 3.5));
        const idx = d.index == null ? '비교 불가' : d.index.toFixed(1);
        const pairs = d.pairs == null ? '기준 분기' : `비교 묶음 ${fmt(d.pairs)}개`;
        showTip(ev, d.quarter, `지수 ${idx} · 단순 중위가 ${d.median_idx.toFixed(1)} · ${pairs}`);
      })
      .on('pointerleave', () => { dots.attr('r', 3.5); hideTip(); });
  };

  // ---------- view from rows (detail) ----------
  const computeView = (rows) => {
    const sorted = rows.slice().sort((a, b) => b.date.localeCompare(a.date));
    const [sf, sd] = (state.sort || 'date_desc').split('_');
    const shown = sf === 'date' && sd !== 'asc' ? sorted : sorted.slice().sort((a, b) => {
      const c = sf === 'date' ? a.date.localeCompare(b.date) : a[sf] - b[sf];
      return (sd === 'asc' ? c : -c) || b.date.localeCompare(a.date);
    });
    const view = { kpi: { count: rows.length }, index: [], dongs: [], quarterly: [], regions: [], complexes: [],
      latest: (state.high === '1' ? shown.filter((r) => r.high) : shown).slice(0, 300), tableCount: state.high === '1' ? shown.filter((r) => r.high).length : rows.length };
    if (!rows.length) return view;
    const last = new Date(sorted[0].date + 'T00:00:00Z');
    const back = (days) => { const d = new Date(last); d.setUTCDate(d.getUTCDate() - days); return d.toISOString().slice(0, 10); };
    const recent = rows.filter((r) => r.date > back(91));
    const prev = rows.filter((r) => r.date > back(456) && r.date <= back(365));
    const pr = recent.length ? Math.round(median(recent, (r) => r.ppy)) : null;
    const pp = prev.length ? median(prev, (r) => r.ppy) : null;
    view.kpi = {
      count: rows.length,
      median_eok: Math.round(median(rows, (r) => r.price) / 100) / 100,
      median_ppy: Math.round(median(rows, (r) => r.ppy)),
      max_eok: d3.max(rows, (r) => r.price) / 10000,
      recent_ppy: pr,
      yoy_pct: pr != null && pp ? Math.round((pr / pp - 1) * 1000) / 10 : null,
      high_share: recent.length ? Math.round(recent.filter((r) => r.high).length / recent.length * 1000) / 10 : null,
      high_recent: recent.filter((r) => r.high).length
    };
    view.index = sameComplexIndex(rows);
    view.dongs = dongAgg(rows);
    view.quarterly = groupPpy(rows, (r) => r.date.slice(0, 4) + ' Q' + (Math.floor((Number(r.date.slice(5, 7)) - 1) / 3) + 1))
      .map((d) => ({ quarter: d.name, median_ppy: d.median_ppy, count: d.count })).sort((a, b) => a.quarter.localeCompare(b.quarter));
    view.regions = groupPpy(rows, (r) => (state.district ? r.dong : r.district)).sort((a, b) => b.median_ppy - a.median_ppy);
    view.complexes = d3.rollups(rows, (v) => ({ median_ppy: Math.round(median(v, (r) => r.ppy)), count: v.length, district: v[0].district, complex: v[0].complex }), (r) => r.district + '|' + r.complex)
      .map(([, v]) => v).filter((d) => state.complex || d.count >= 3).sort((a, b) => b.median_ppy - a.median_ppy).slice(0, 15);
    return view;
  };
  const dongAgg = (rows) => d3.rollups(rows, (v) => ({ n: v.length, ppy: Math.round(median(v, (r) => r.ppy)), hs: Math.round(v.filter((r) => r.high).length / v.length * 1000) / 10 }), (r) => r.code, (r) => r.dong)
    .flatMap(([c, ds]) => ds.map(([d, v]) => ({ c, d, ...v })));

  // ---------- KPIs, lead, table ----------
  const renderKpis = (k, index) => {
    $('k-count').textContent = fmt(k.count);
    const lead = $('lead');
    if (!k.count) {
      ['k-median', 'k-ppy', 'k-high'].forEach((id) => { $(id).textContent = '—'; });
      $('k-high-sub').textContent = '\u00a0';
      lead.textContent = '선택한 조건에 맞는 거래가 없습니다. 필터를 넓혀 보세요.';
      return;
    }
    $('k-median').textContent = k.median_eok.toFixed(2);
    $('k-ppy').textContent = fmt(k.median_ppy);
    $('k-high').textContent = k.high_share == null ? '—' : k.high_share.toFixed(1);
    $('k-high-sub').textContent = k.high_share == null ? '\u00a0' : `${fmt(k.high_recent)}건이 2024년 이후 최고가 경신`;
    lead.replaceChildren();
    const t = (s) => lead.append(document.createTextNode(s));
    const b = (s) => { const e = document.createElement('b'); e.textContent = s; lead.append(e); };
    t('선택한 조건의 거래는 '); b(fmt(k.count)); t('건입니다.');
    if (k.high_share != null && k.high_recent > 0) { t(' 최근 3개월 거래의 '); b(k.high_share.toFixed(1) + '%'); t('가 2024년 이후 같은 단지·평형 최고가를 새로 썼습니다.'); }
    const pts = (index || []).filter((d) => d.index != null);
    const lastQ = pts[pts.length - 1];
    const prevQ = lastQ && pts.find((d) => d.quarter === (Number(lastQ.quarter.slice(0, 4)) - 1) + lastQ.quarter.slice(4));
    if (lastQ && prevQ) {
      const c = Math.round((lastQ.index / prevQ.index - 1) * 1000) / 10;
      t(' 같은 단지·평형 가격은 ' + qLabel(prevQ.quarter) + '보다 ' + qLabel(lastQ.quarter) + '에 '); b((c > 0 ? '+' : '') + c.toFixed(1) + '%'); t(c >= 0 ? ' 올랐습니다.' : ' 내렸습니다.');
    } else t(' 같은 단지·평형으로 1년 전과 비교할 거래는 부족합니다.');
  };

  // ---------- hero stat ----------
  const qLabel = (q) => q.slice(2, 4) + '년 ' + q.slice(6) + '분기' + (q === partialQuarter() ? '*' : '');
  const drawHeroStat = (index) => {
    const pts = (index || []).filter((d) => d.index != null);
    const lastQ = pts[pts.length - 1];
    const prevQ = lastQ && pts.find((d) => d.quarter === (Number(lastQ.quarter.slice(0, 4)) - 1) + lastQ.quarter.slice(4));
    const big = $('hs-big'), sub = $('hs-sub'), el = $('hs-spark');
    el.replaceChildren();
    if (!lastQ || !prevQ) { big.textContent = '—'; sub.textContent = '비교할 거래가 부족해요'; return; }
    const c = Math.round((lastQ.index / prevQ.index - 1) * 1000) / 10;
    big.textContent = (c > 0 ? '+' : '') + c.toFixed(1) + '%';
    sub.textContent = qLabel(prevQ.quarter) + ' → ' + qLabel(lastQ.quarter) + ' · 지수 ' + lastQ.index.toFixed(1);
    const W = Math.max(160, el.clientWidth), H = 54, accent = css('--accent');
    const svg = d3.select(el).append('svg').attr('viewBox', `0 0 ${W} ${H}`).attr('preserveAspectRatio', 'none').attr('aria-hidden', 'true');
    const x = d3.scalePoint(pts.map((d) => d.quarter), [2, W - 4]);
    const y = d3.scaleLinear(d3.extent(pts, (d) => d.index), [H - 4, 4]);
    svg.append('path').datum(pts).attr('fill', gradient(svg, 'g-spark', accent, accent, true)).attr('d', d3.area((d) => x(d.quarter), H, (d) => y(d.index)));
    svg.append('path').datum(pts).attr('fill', 'none').attr('stroke', accent).attr('stroke-width', 2).attr('d', d3.line((d) => x(d.quarter), (d) => y(d.index)));
    svg.append('circle').attr('cx', x(lastQ.quarter)).attr('cy', y(lastQ.index)).attr('r', 3.5).attr('fill', accent);
  };

  // ---------- active filters, presets, sort headers ----------
  const AREA = { '0-60': [null, 60], '60-85': [60.01, 85], '85-': [85.01, null] };
  const areaKey = () => Object.keys(AREA).find((k) => String(AREA[k][0] ?? '') === String(state.area_min ?? '') && String(AREA[k][1] ?? '') === String(state.area_max ?? ''))
    ?? (state.area_min === undefined && state.area_max === undefined ? '' : null);
  const rangeText = (lo, hi, unit) => (lo !== undefined && hi !== undefined ? `${lo}~${hi}${unit}` : lo !== undefined ? `${lo}${unit} 이상` : `${hi}${unit} 이하`);
  const renderActive = () => {
    const chips = [];
    const add = (text, patch) => chips.push([text, patch]);
    if (state.district) add(state.district, { district: null, dong: null, complex: null });
    if (state.dong) add(state.dong, { dong: null, complex: null });
    if (state.complex) add(state.complex, { complex: null });
    if (state.from || state.to) add('계약 ' + (state.from ? monthLabel(state.from) : '처음') + '~' + (state.to ? monthLabel(state.to) : '마지막'), { from: null, to: null });
    if (state.deal === 'all') add('직거래 포함', { deal: null });
    if (state.deal === 'direct') add('직거래만', { deal: null });
    if (state.bulk === '1') add('대량 거래 포함', { bulk: null });
    if (state.high === '1') add('표: 신고가만', { high: null });
    const ak = areaKey();
    if (ak) add({ '0-60': '전용 60㎡ 이하', '60-85': '전용 60~85㎡', '85-': '전용 85㎡ 초과' }[ak], { area_min: null, area_max: null });
    else if (ak === null) add('전용 ' + rangeText(state.area_min, state.area_max, '㎡'), { area_min: null, area_max: null });
    if (state.floor_min !== undefined || state.floor_max !== undefined) add(rangeText(state.floor_min, state.floor_max, '층'), { floor_min: null, floor_max: null });
    if (state.built_min !== undefined || state.built_max !== undefined) add('건축 ' + rangeText(state.built_min, state.built_max, '년'), { built_min: null, built_max: null });
    if (state.price_min !== undefined || state.price_max !== undefined) add(rangeText(state.price_min, state.price_max, '억'), { price_min: null, price_max: null });
    const box = $('active-chips');
    box.replaceChildren(...chips.map(([text, patch]) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'achip'; b.textContent = text;
      b.setAttribute('aria-label', text + ' 필터 해제');
      const x = document.createElement('span'); x.textContent = '×'; b.append(x);
      b.addEventListener('click', () => set(patch));
      return b;
    }));
    $('active').hidden = !chips.length;
    const k = areaKey();
    document.querySelectorAll('.pill[data-area]').forEach((pl) => pl.setAttribute('aria-pressed', String(pl.dataset.area === k)));
    const [sf, sd] = (state.sort || 'date_desc').split('_');
    document.querySelectorAll('.sort').forEach((bt) => {
      const on = bt.dataset.sort === sf;
      bt.classList.toggle('on', on);
      bt.dataset.dir = on ? (sd || 'desc') : '';
      const th = bt.closest('th');
      if (on) th.setAttribute('aria-sort', sd === 'asc' ? 'ascending' : 'descending'); else th.removeAttribute('aria-sort');
    });
    const names = { date: '계약일', area: '전용면적', floor: '층', built: '건축년도', price: '거래금액', ppy: '3.3㎡당 가격' };
    $('t-sort').textContent = sf === 'date' && sd !== 'asc' ? '최신순' : `${names[sf]} ${sd === 'asc' ? '낮은' : '높은'}순`;
  };
  document.querySelectorAll('.pill[data-area]').forEach((pl) => pl.addEventListener('click', () => {
    const r = AREA[pl.dataset.area] || [null, null];
    set({ area_min: r[0], area_max: r[1] });
  }));
  document.querySelectorAll('.sort').forEach((bt) => bt.addEventListener('click', () => {
    const [sf, sd] = (state.sort || 'date_desc').split('_');
    const f = bt.dataset.sort;
    const next = f === sf ? `${f}_${sd === 'asc' ? 'desc' : 'asc'}` : `${f}_desc`;
    set({ sort: next === 'date_desc' ? null : next });
  }));
  const renderTable = (latest) => {
    const tb = $('rows');
    tb.replaceChildren();
    if (!latest.length) { const tr = tb.insertRow(); const td = tr.insertCell(); td.colSpan = 9; td.className = 'empty'; td.textContent = '조건에 맞는 거래가 없어요.'; return; }
    const frag = document.createDocumentFragment();
    for (const r of latest) {
      const tr = document.createElement('tr');
      for (const [v, n, badge] of [[r.date], [r.district], [r.dong], [r.complex, 0, r.high], [r.area, 1], [r.floor, 1], [r.built, 1], [(r.price / 10000).toFixed(2), 1], [fmt(r.ppy), 1]]) {
        const td = document.createElement('td'); td.textContent = String(v); if (n) td.className = 'num';
        if (badge) { const s2 = document.createElement('span'); s2.className = 'badge'; s2.textContent = '신고가'; td.append(s2); }
        tr.append(td);
      }
      frag.append(tr);
    }
    tb.append(frag);
  };

  // ---------- dong map ----------
  const MAP_METRIC = { n: { label: '거래 건수', unit: '건', f: (v) => fmt(Math.round(v)) }, ppy: { label: '3.3㎡당 중위가', unit: '만원', f: (v) => fmt(Math.round(v)) }, hs: { label: '신고가 비중', unit: '%', f: (v) => v.toFixed(1) } };
  const drawMap = (dongs) => {
    const el = $('map');
    const metric = MAP_METRIC[state.map] ? state.map : 'n';
    document.querySelectorAll('.pill[data-map]').forEach((pl) => pl.setAttribute('aria-pressed', String(pl.dataset.map === metric)));
    if (!GEO) return empty(el, '지도 경계를 불러오지 못했어요.');
    const M = MAP_METRIC[metric];
    $('map-title').textContent = `법정동별 ${M.label}`;
    const byKey = new Map(dongs.map((d) => [d.c + '|' + d.d, d]));
    const val = (d) => (!d ? null : metric !== 'n' && d.n < 5 ? null : d[metric]);
    const vals = dongs.map(val).filter((v) => v != null).sort(d3.ascending);
    const lo = css('--track'), hi = css('--accent');
    const color = vals.length ? d3.scaleQuantile(vals, d3.quantize(d3.interpolateRgb(d3.interpolateRgb(lo, hi)(0.12), hi), 5)) : () => lo;
    const selCode = state.district ? (districtByName(state.district) || {}).code : null;
    const focus = selCode ? { type: 'FeatureCollection', features: GEO.features.filter((f) => f.properties.c === selCode) } : GEO;
    const W = Math.max(280, el.clientWidth), H = Math.round(Math.min(Math.max(W * 0.72, 300), 560));
    const proj = d3.geoMercator().fitExtent([[6, 6], [W - 6, H - 6]], focus.features.length ? focus : GEO);
    const path = d3.geoPath(proj);
    el.replaceChildren();
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img')
      .attr('aria-label', `서울 법정동별 ${M.label} 지도`);
    const nameOf = (code) => (SUMMARY.districts.find((d) => d.code === code) || {}).name || '';
    svg.append('g').selectAll('path').data(GEO.features).join('path')
      .attr('class', (f) => 'dong' + (selCode && f.properties.c !== selCode ? ' dim' : '') + (state.dong && f.properties.c === selCode && f.properties.d === state.dong ? ' sel' : ''))
      .attr('d', path)
      .attr('fill', (f) => { const v = val(byKey.get(f.properties.c + '|' + f.properties.d)); return v == null ? lo : color(v); })
      .on('pointerenter pointermove', (ev, f) => {
        const d = byKey.get(f.properties.c + '|' + f.properties.d);
        const body = d ? `거래 ${fmt(d.n)}건 · 3.3㎡당 ${d.n >= 5 ? fmt(d.ppy) + '만원' : '—'} · 신고가 ${d.n >= 5 ? d.hs.toFixed(1) + '%' : '—'}` : '조건에 맞는 거래 없음';
        showTip(ev, `${nameOf(f.properties.c)} ${f.properties.d}`, body);
      })
      .on('pointerleave', hideTip)
      .on('click', (ev, f) => {
        hideTip();
        const dn = nameOf(f.properties.c);
        if (!dn) return;
        if (state.district === dn && state.dong === f.properties.d) set({ dong: null, complex: null });
        else set({ district: dn, dong: f.properties.d, complex: null });
      });
    svg.selectAll('path.sel').raise();
    const lg = $('map-legend');
    lg.replaceChildren();
    if (vals.length) {
      const breaks = [vals[0], ...color.quantiles(), vals[vals.length - 1]];
      color.range().forEach((c, i) => {
        const it = document.createElement('div'); it.className = 'lg-item';
        const sw = document.createElement('span'); sw.className = 'lg-sw'; sw.style.background = c;
        const tx = document.createElement('span'); tx.textContent = M.f(breaks[i]) + (i === color.range().length - 1 ? `~${M.f(breaks[i + 1])}${M.unit}` : '');
        it.append(sw, tx); lg.append(it);
      });
    }
    const na = document.createElement('span'); na.className = 'lg-na'; na.append(document.createElement('span'), document.createTextNode(metric === 'n' ? '거래 없음' : '거래 5건 미만·없음'));
    lg.append(na);
  };
  document.querySelectorAll('.pill[data-map]').forEach((pl) => pl.addEventListener('click', () => set({ map: pl.dataset.map === 'n' ? null : pl.dataset.map })));

  // ---------- complex detail panel ----------
  const CP_COLORS = ['--accent', '--accent2', '--accent3', '#8a6fbf', '#c08a2b', '#5f7a8a', '#3f9e6b', '#b5651d'];
  const drawComplexPanel = (rows) => {
    const panel = $('complex-panel');
    panel.hidden = !state.complex;
    if (!state.complex) return;
    $('cp-title').textContent = state.complex;
    $('cp-where').textContent = [state.district, rows[0] ? rows[0].dong : state.dong].filter(Boolean).join(' ') + (rows[0] && rows[0].built ? ` · ${rows[0].built}년 준공` : '');
    const groups = d3.groups(rows, (r) => Math.round(r.area)).sort((a, b) => a[0] - b[0]);
    const color = new Map(groups.map(([k], i) => { const c = CP_COLORS[i % CP_COLORS.length]; return [k, c.startsWith('--') ? css(c) : c]; }));
    const tb = $('cp-rows');
    tb.replaceChildren();
    for (const [k, v] of groups) {
      const last = v.reduce((a, b) => (b.date > a.date ? b : a));
      const tr = document.createElement('tr');
      const cells = [[`${k}㎡`], [fmt(v.length), 1], [(median(v, (r) => r.price) / 10000).toFixed(2), 1], [(d3.max(v, (r) => r.price) / 10000).toFixed(2), 1], [`${(last.price / 10000).toFixed(2)} · ${last.date.slice(2)}`, 1]];
      cells.forEach(([t, n], i) => {
        const td = document.createElement('td'); if (n) td.className = 'num';
        if (i === 0) { const sw = document.createElement('span'); sw.className = 'swatch'; sw.style.background = color.get(k); td.append(sw); }
        td.append(document.createTextNode(t)); tr.append(td);
      });
      tb.append(tr);
    }
    if (!groups.length) { const tr = tb.insertRow(); const td = tr.insertCell(); td.colSpan = 5; td.className = 'empty'; td.textContent = '조건에 맞는 거래가 없어요.'; }
    const el = $('cp-chart');
    if (!rows.length) { $('cp-legend').textContent = ''; return empty(el, '조건에 맞는 거래가 없어요.'); }
    el.replaceChildren();
    const W = Math.max(280, el.clientWidth), H = 280, m = { t: 12, r: 12, b: 28, l: 44 };
    const svg = d3.select(el).append('svg').attr('width', W).attr('height', H).attr('role', 'img').attr('aria-label', `${state.complex} 거래가 분포(억원), 계약일별`);
    const t0 = new Date(SUMMARY.start + '-01T00:00:00Z'), t1 = new Date(SUMMARY.end + '-28T00:00:00Z');
    const x = d3.scaleUtc([t0, t1], [m.l, W - m.r]);
    const y = d3.scaleLinear(d3.extent(rows, (r) => r.price / 10000), [H - m.b, m.t]).nice();
    svg.append('g').attr('transform', `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r))).call((g) => g.select('.domain').remove());
    svg.append('g').attr('transform', `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(Math.max(2, Math.floor(W / 90))).tickFormat(d3.utcFormat('%y.%m')).tickSizeOuter(0));
    const hot = css('--hot');
    svg.append('g').selectAll('circle').data(rows.slice().sort((a, b) => a.high - b.high)).join('circle')
      .attr('cx', (r) => x(new Date(r.date + 'T00:00:00Z'))).attr('cy', (r) => y(r.price / 10000)).attr('r', (r) => (r.high ? 5 : 3.8))
      .attr('fill', (r) => color.get(Math.round(r.area))).attr('fill-opacity', 0.85)
      .attr('stroke', (r) => (r.high ? hot : css('--panel'))).attr('stroke-width', (r) => (r.high ? 2 : 1))
      .on('pointerenter pointermove', (ev, r) => showTip(ev, `${r.date} · ${r.area}㎡ ${r.floor}층`, `${(r.price / 10000).toFixed(2)}억 · 3.3㎡당 ${fmt(r.ppy)}만원${r.high ? ' · 신고가' : ''}${r.deal === '직거래' ? ' · 직거래' : ''}`))
      .on('pointerleave', hideTip);
    const lg = $('cp-legend');
    lg.replaceChildren(...groups.map(([k, v]) => { const sp = document.createElement('span'); const sw = document.createElement('span'); sw.className = 'swatch'; sw.style.background = color.get(k); sp.append(sw, document.createTextNode(` ${k}㎡ (${v.length})`)); sp.style.marginRight = '10px'; return sp; }));
  };

  // ---------- data for the current filters ----------
  const busy = (text) => { const l = $('loading'); l.hidden = !text; l.textContent = text || ''; document.body.classList.toggle('busy', !!text); };
  const detailRows = async () => {
    if (state.district) {
      const d = districtByName(state.district);
      return d ? loadGu(d) : [];
    }
    return (await Promise.all(SUMMARY.districts.map(loadGu))).flat();
  };

  let renderSeq = 0;
  const render = async () => {
    if (!SUMMARY) return;
    const seq = ++renderSeq;
    $('chip-deal').textContent = state.deal === 'all' ? '직거래 포함' : state.deal === 'direct' ? '직거래만' : '직거래 제외';
    let view, inD = [];
    if (needsDetail()) {
      const pending = state.district ? !guCache.has((districtByName(state.district) || {}).code) : SUMMARY.districts.some((d) => !guCache.has(d.code));
      if (pending) busy(state.district ? `${state.district} 거래를 불러오는 중…` : '서울 전체 상세 거래를 불러오는 중… (처음 한 번, 수 MB)');
      let rows;
      try { rows = await detailRows(); } catch (e) { busy(''); flash('거래 파일을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.'); return; }
      if (seq !== renderSeq) return;
      busy('');
      inD = state.district ? rows : [];
      const fr = filtered(rows);
      view = computeView(fr);
      view.complexRows = state.complex ? fr : [];
      // 지도는 동·단지 선택을 빼고 칠해서 주변 동과 비교할 수 있게 함 (선택은 테두리로 표시)
      if (state.dong || state.complex) view.dongs = dongAgg(filtered(rows, { ...state, dong: undefined, complex: undefined }));
    } else {
      busy('');
      const v = SUMMARY.variants[state.deal === 'all' ? 'all' : state.deal === 'direct' ? 'direct' : 'brokered'];
      view = v || computeView([]);
    }
    renderControls(inD);
    renderKpis(view.kpi, view.index);
    drawHeroStat(view.index);
    renderActive();
    drawIndex(view.index || []);
    drawMap(view.dongs || []);
    drawTrend(view.quarterly);
    drawRegion(view.regions, state.district ? 'dong' : 'district');
    drawComplex(view.complexes);
    renderTable(view.latest);
    $('t-count').textContent = fmt(view.tableCount ?? view.kpi.count);
    drawComplexPanel(view.complexRows || []);
  };

  let rt;
  window.addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(render, 150); });
  window.addEventListener('popstate', () => { readUrl(); render(); });

  readUrl();
  Promise.all([d3.json('data/summary.json'), d3.json('data/geo/seoul_dong.json').catch(() => null)]).then(([summary, geo]) => {
    SUMMARY = summary;
    GEO = geo;
    $('chip-period').textContent = `${monthLabel(summary.start)}~${monthLabel(summary.end)} 계약분`;
    $('chip-asof').textContent = '기준일 ' + summary.asof;
    render();
  }).catch(() => { $('lead').textContent = '데이터를 불러오지 못했어요. 잠시 뒤 새로고침해 주세요.'; });
})();
