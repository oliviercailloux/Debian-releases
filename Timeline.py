#!/usr/bin/env python3
"""Generate a self-contained HTML timeline (crosses on a line per major version)
from Releases.json. The JSON is embedded verbatim and rendered client-side,
so the single source of truth stays the JSON file."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
DATA_FILE = HERE / "Releases.json"
OUT_FILE = HERE / "Timeline.html"

# Categorical palette slots 1-6, fixed order (see dataviz skill palette.md, light mode).
SLOTS = ["#2a78d6", "#008300", "#e87ba4", "#eda100", "#1baf7a", "#eb6834"]

HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Debian release timeline</title>
<style>
  .viz-root {{
    --surface-1:      #fcfcfb;
    --page-plane:     #f9f9f7;
    --text-primary:   #0b0b0b;
    --text-secondary: #52514e;
    --text-muted:     #898781;
    --gridline:       #e1e0d9;
    --baseline:       #c3c2b7;
    --border:         rgba(11,11,11,0.10);
    padding: 24px;
  }}

  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--page-plane);
    font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
    color: var(--text-primary);
  }}
  h1 {{ font-size: 18px; margin: 0 0 4px; }}
  .subtitle {{ color: var(--text-secondary); font-size: 13px; margin: 0 0 18px; }}

  .viz-root.fit-height {{
    height: 100vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }}
  .viz-root.fit-height .scroll-wrap {{
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
  }}

  .scroll-wrap {{
    display: grid;
    overflow-x: auto;
    background: var(--surface-1);
    border: 1px solid var(--border);
    border-radius: 8px;
  }}
  svg {{ display: block; }}
  #chart, #labels-overlay, #header-overlay, #corner-overlay {{ grid-area: 1 / 1; }}
  #labels-overlay {{
    position: sticky;
    left: 0;
    z-index: 1;
    justify-self: start;
    pointer-events: none;
  }}
  #header-overlay {{
    position: sticky;
    top: 0;
    z-index: 2;
    justify-self: start;
    align-self: start;
    pointer-events: none;
  }}
  #corner-overlay {{
    position: sticky;
    top: 0;
    left: 0;
    z-index: 3;
    justify-self: start;
    align-self: start;
    pointer-events: none;
  }}

  text {{ fill: var(--text-primary); }}
  .year-label {{ fill: var(--text-muted); font-size: 13px; }}
  .year-grid {{ stroke: var(--gridline); stroke-width: 1; }}
  .month-label {{ fill: var(--text-muted); font-size: 9.5px; }}
  .month-grid {{ stroke: var(--gridline); stroke-width: 0.5; }}
  .gap-line {{ stroke-width: 1.4; stroke-dasharray: 3 3; opacity: 0.6; }}
  .gap-tick {{ stroke-width: 1.4; opacity: 0.6; }}
  .gap-label {{ fill: var(--text-secondary); font-size: 10px; }}
  .row-line {{ stroke-width: 2; opacity: 0.55; }}
  .row-label {{ font-size: 14px; font-weight: 600; }}
  .point-label {{ fill: var(--text-secondary); font-size: 10.5px; }}
  .cross {{ stroke-width: 2.2; cursor: pointer; }}
  .hit {{ fill: transparent; cursor: pointer; }}
  .cross-group:hover .cross, .cross-group:focus .cross {{
    stroke-width: 3.4;
  }}

  #tooltip {{
    position: fixed;
    pointer-events: none;
    background: var(--text-primary);
    color: var(--surface-1);
    font-size: 12.5px;
    padding: 6px 9px;
    border-radius: 6px;
    transform: translateY(-100%);
    white-space: nowrap;
    opacity: 0;
    transition: opacity 0.08s ease;
    z-index: 10;
  }}
  #tooltip .tt-value {{ font-weight: 700; }}
  #tooltip.visible {{ opacity: 1; }}
</style>
</head>
<body>
<div class="viz-root">
  <h1>Debian release timeline</h1>
  <p class="subtitle">Hover or focus a cross for the exact date. Clicking a major-release cross opens its release page.</p>
  <div class="scroll-wrap">
    <svg id="chart" role="img" aria-label="Debian release timeline"></svg>
    <svg id="labels-overlay" aria-hidden="true"></svg>
    <svg id="header-overlay" aria-hidden="true"></svg>
    <svg id="corner-overlay" aria-hidden="true"></svg>
  </div>
</div>
<div id="tooltip" role="tooltip"></div>
<script id="data" type="application/json">{data_json}</script>
<script>
(function() {{
  const data = JSON.parse(document.getElementById('data').textContent);
  const slots = {slots};

  const params = new URLSearchParams(location.search);
  const fromVersion = Number(params.get('from'));
  const lang = params.get('lang') || undefined;
  const fitHeight = !params.has('export');
  if (fitHeight) document.querySelector('.viz-root').classList.add('fit-height');

  const allRows = Object.keys(data.releases)
    .sort((a, b) => parseFloat(a) - parseFloat(b));
  const allParsed = {{}};
  allRows.forEach(v => {{
    allParsed[v] = data.releases[v].map(([name, d]) => [name, new Date(d + 'T00:00:00')]);
  }});

  // Predict the next major release from the exponentially-weighted average gap
  // between past x.0 dates: each gap further back is weighted by DECAY relative
  // to the next one, so recency weighting doesn't depend on history length.
  // Always computed from the full history so `from` only affects what's displayed.
  const DECAY = 0.7;
  const allMajorDates = allRows.map(v => allParsed[v][0][1]);
  const majorGapsDays = [];
  for (let i = 1; i < allMajorDates.length; i++) {{
    majorGapsDays.push((allMajorDates[i] - allMajorDates[i - 1]) / 86400000);
  }}
  let weightedSum = 0, weightTotal = 0;
  const n = majorGapsDays.length;
  majorGapsDays.forEach((gap, i) => {{
    const weight = Math.pow(DECAY, n - 1 - i);
    weightedSum += gap * weight;
    weightTotal += weight;
  }});
  const avgGapDays = weightedSum / weightTotal;
  const lastVersion = Math.trunc(parseFloat(allRows[allRows.length - 1]));
  const predictedVersion = String(lastVersion + 1);
  const predictedDate = new Date(allMajorDates[allMajorDates.length - 1].getTime() + avgGapDays * 86400000);

  const realRows = allRows.filter(v => !fromVersion || parseFloat(v) >= fromVersion);
  const parsed = {{}};
  realRows.forEach(v => {{ parsed[v] = allParsed[v]; }});

  const rows = [...realRows, predictedVersion];
  parsed[predictedVersion] = [[`${{predictedVersion}}.0 (predicted)`, predictedDate]];

  const allDates = [...realRows.flatMap(v => parsed[v].map(([, d]) => d)), predictedDate];
  const start = new Date(Math.min(...allDates));
  const asOf = new Date((data.as_of || new Date().toISOString().slice(0, 10)) + 'T00:00:00');
  const end = new Date(Math.max(asOf, Math.max(...allDates)));
  const totalDays = Math.max(1, (end - start) / 86400000);

  const marginLeftCompact = 16, marginRight = 40, marginTop = 40, rowHeight = 85, plotInset = marginRight;
  const headerHeight = marginTop + 8;
  const height = marginTop + rows.length * rowHeight + 20;
  const monthsSpan = (end.getFullYear() - start.getFullYear()) * 12 + (end.getMonth() - start.getMonth()) + 1;
  const comfortableMonthPx = 7;

  const svg = document.getElementById('chart');
  const labelsOverlay = document.getElementById('labels-overlay');
  const headerOverlay = document.getElementById('header-overlay');
  const cornerOverlay = document.getElementById('corner-overlay');
  const scrollWrap = document.querySelector('.scroll-wrap');

  let plotWidth, width, xOf, marginLeft, showRowLabels;

  const NS = 'http://www.w3.org/2000/svg';
  const el = (tag, attrs) => {{
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    return e;
  }};

  const rowLabelGapToAxis = 18, rowLabelLeftPad = 4;
  const rowLabels = rows.map(v => (data.codenames && data.codenames[v]) || `Debian ${{v}}`);
  const maxRowLabelWidth = Math.max(...rowLabels.map(text => {{
    const probe = el('text', {{ class: 'row-label' }});
    probe.textContent = text;
    probe.style.visibility = 'hidden';
    svg.appendChild(probe);
    const w = probe.getBBox().width;
    svg.removeChild(probe);
    return w;
  }}));
  const marginLeftFull = Math.ceil(maxRowLabelWidth) + rowLabelGapToAxis + rowLabelLeftPad;

  const tooltip = document.getElementById('tooltip');

  function colorFor(i) {{
    return slots[i % slots.length];
  }}

  const monthInitialFormat = new Intl.DateTimeFormat(lang, {{ month: 'narrow' }});

  function render(widthOverride) {{
    svg.textContent = '';

    const containerWidth = widthOverride
      || Math.max(scrollWrap.clientWidth || 1000, marginLeftFull + monthsSpan * comfortableMonthPx + marginRight);
    const roomForMonthsFull = containerWidth - marginLeftFull - marginRight;
    showRowLabels = roomForMonthsFull / monthsSpan >= comfortableMonthPx;
    marginLeft = showRowLabels ? marginLeftFull : marginLeftCompact;
    plotWidth = Math.max(300, containerWidth - marginLeft - marginRight - plotInset);
    width = marginLeft + plotInset + plotWidth + marginRight;
    xOf = (date) => marginLeft + plotInset + ((date - start) / 86400000) / totalDays * plotWidth;
    svg.setAttribute('viewBox', `0 0 ${{width}} ${{height}}`);
    svg.setAttribute('width', width);
    svg.setAttribute('height', height);

    headerOverlay.textContent = '';
    headerOverlay.setAttribute('viewBox', `0 0 ${{width}} ${{headerHeight}}`);
    headerOverlay.setAttribute('width', width);
    headerOverlay.setAttribute('height', headerHeight);
    headerOverlay.appendChild(el('rect', {{ x: 0, y: 0, width, height: headerHeight, fill: 'var(--surface-1)' }}));

    cornerOverlay.textContent = '';
    cornerOverlay.setAttribute('viewBox', `0 0 ${{marginLeft}} ${{headerHeight}}`);
    cornerOverlay.setAttribute('width', marginLeft);
    cornerOverlay.setAttribute('height', headerHeight);
    cornerOverlay.appendChild(el('rect', {{ x: 0, y: 0, width: marginLeft, height: headerHeight, fill: 'var(--surface-1)' }}));

    let cursor = new Date(start.getFullYear(), start.getMonth(), 1);
    if (cursor.getMonth() !== 0) {{
      const xYearMid = (xOf(cursor) + xOf(new Date(cursor.getFullYear() + 1, 0, 1))) / 2;
      const yt = el('text', {{
        class: 'year-label', x: xYearMid.toFixed(1), y: marginTop - 18, 'text-anchor': 'middle',
      }});
      yt.textContent = cursor.getFullYear();
      svg.appendChild(yt);
      headerOverlay.appendChild(yt.cloneNode(true));
    }}
    while (cursor <= end) {{
      const x = xOf(cursor);
      const next = new Date(cursor.getFullYear(), cursor.getMonth() + 1, 1);
      const xMid = (x + xOf(next)) / 2;
      if (cursor.getMonth() === 0) {{
        svg.appendChild(el('line', {{
          class: 'year-grid', x1: x.toFixed(1), y1: marginTop - 10,
          x2: x.toFixed(1), y2: height - 30,
        }}));
        const xYearMid = (x + xOf(new Date(cursor.getFullYear() + 1, 0, 1))) / 2;
        const yt = el('text', {{
          class: 'year-label', x: xYearMid.toFixed(1), y: marginTop - 18, 'text-anchor': 'middle',
        }});
        yt.textContent = cursor.getFullYear();
        svg.appendChild(yt);
        headerOverlay.appendChild(yt.cloneNode(true));
      }} else {{
        svg.appendChild(el('line', {{
          class: 'month-grid', x1: x.toFixed(1), y1: marginTop - 4,
          x2: x.toFixed(1), y2: height - 30,
        }}));
      }}
      const t = el('text', {{
        class: 'month-label', x: xMid.toFixed(1), y: marginTop - 8, 'text-anchor': 'middle',
      }});
      t.textContent = monthInitialFormat.format(cursor);
      svg.appendChild(t);
      headerOverlay.appendChild(t.cloneNode(true));
      cursor = next;
    }}
    headerOverlay.appendChild(el('line', {{
      class: 'year-grid', x1: 0, y1: (headerHeight - 0.5).toFixed(1),
      x2: width, y2: (headerHeight - 0.5).toFixed(1),
    }}));
    {{
      const x = xOf(cursor);
      svg.appendChild(el('line', {{
        class: cursor.getMonth() === 0 ? 'year-grid' : 'month-grid',
        x1: x.toFixed(1), y1: marginTop - 4, x2: x.toFixed(1), y2: height - 30,
      }}));
    }}

    const majorPoints = rows.map(v => [v, parsed[v][0][1]]);

    rows.forEach((v, i) => {{
      const y = marginTop + i * rowHeight + 40;
      const entries = parsed[v];
      const predicted = v === predictedVersion;
      const color = predicted ? 'var(--text-muted)' : colorFor(i);
      const codename = (data.codenames && data.codenames[v]) || '';
      const label = rowLabels[i];

      const x0 = xOf(entries[0][1]), x1 = xOf(entries[entries.length - 1][1]);
      if (!predicted) {{
        svg.appendChild(el('line', {{
          class: 'row-line', x1: x0.toFixed(1), y1: y, x2: x1.toFixed(1), y2: y, stroke: color,
        }}));
      }}

      if (i > 0) {{
        const [prevV, prevDate] = majorPoints[i - 1];
        const gapX0 = xOf(prevDate);
        const days = Math.round((entries[0][1] - prevDate) / 86400000);
        const months = Math.round(days / 30.4368);
        if (gapX0 < x0 - 4) {{
          svg.appendChild(el('line', {{
            class: 'gap-line', x1: gapX0.toFixed(1), y1: y, x2: x0.toFixed(1), y2: y,
            stroke: 'var(--text-muted)',
          }}));
          [gapX0, x0].forEach(x => {{
            svg.appendChild(el('line', {{
              class: 'gap-tick', x1: x.toFixed(1), y1: y - 4, x2: x.toFixed(1), y2: y + 4,
              stroke: 'var(--text-muted)',
            }}));
          }});
          const gapLabel = el('text', {{
            class: 'gap-label', x: ((gapX0 + x0) / 2).toFixed(1), y: y - 8, 'text-anchor': 'middle',
          }});
          gapLabel.textContent = predicted
            ? `${{prevV}}→${{v}} (predicted): ${{days}} d (${{months}} mo)`
            : `${{prevV}}→${{v}}: ${{days}} d (${{months}} mo)`;
          svg.appendChild(gapLabel);
        }}
      }}

      if (showRowLabels) {{
        const rowLabel = el('text', {{
          class: 'row-label', x: marginLeft - rowLabelGapToAxis, y: y + 4, 'text-anchor': 'end', fill: color,
        }});
        rowLabel.textContent = label;
        svg.appendChild(rowLabel);
      }}

      entries.forEach(([name, date], j) => {{
        const x = xOf(date);
        const size = 7;
        const group = el('g', {{ class: 'cross-group', tabindex: '0' }});

        const hit = el('circle', {{ class: 'hit', cx: x.toFixed(1), cy: y, r: 14 }});
        const cross = el('path', {{
          class: predicted ? 'cross cross-predicted' : 'cross',
          d: `M${{(x - size).toFixed(1)}},${{(y - size).toFixed(1)}} L${{(x + size).toFixed(1)}},${{(y + size).toFixed(1)}} `
           + `M${{(x - size).toFixed(1)}},${{(y + size).toFixed(1)}} L${{(x + size).toFixed(1)}},${{(y - size).toFixed(1)}}`,
          stroke: color,
        }});
        group.appendChild(hit);
        group.appendChild(cross);

        const up = j % 2 === 1;
        const ty = up ? y - 14 : y + 22;
        const pointLabel = el('text', {{
          class: 'point-label', x: x.toFixed(1), y: ty, 'text-anchor': 'middle',
          transform: `rotate(-40 ${{x.toFixed(1)}} ${{ty}})`,
        }});
        pointLabel.textContent = name;
        svg.appendChild(pointLabel);

        const dateStr = date.toLocaleDateString(lang, {{ year: 'numeric', month: 'long', day: 'numeric' }});

        function showTip(clientX, clientY) {{
          tooltip.innerHTML = '';
          const strong = document.createElement('span');
          strong.className = 'tt-value';
          strong.textContent = `Debian ${{name}}`;
          const sep = document.createTextNode(' — ');
          const when = document.createTextNode(dateStr);
          tooltip.appendChild(strong);
          tooltip.appendChild(sep);
          tooltip.appendChild(when);
          tooltip.style.top = (clientY - 12) + 'px';
          tooltip.classList.add('visible');
          const rect = tooltip.getBoundingClientRect();
          const left = Math.min(
            Math.max(clientX - rect.width / 2, 4),
            window.innerWidth - rect.width - 4,
          );
          tooltip.style.left = left + 'px';
        }}
        function hideTip() {{ tooltip.classList.remove('visible'); }}

        group.addEventListener('pointermove', (e) => showTip(e.clientX, e.clientY));
        group.addEventListener('pointerenter', (e) => showTip(e.clientX, e.clientY));
        group.addEventListener('pointerleave', hideTip);
        group.addEventListener('focus', () => {{
          const r = hit.getBoundingClientRect();
          showTip(r.left + r.width / 2, r.top);
        }});
        group.addEventListener('blur', hideTip);

        if (j === 0 && codename) {{
          const link = el('a', {{ href: `https://www.debian.org/releases/${{codename}}/`, target: '_blank', rel: 'noopener' }});
          link.appendChild(group);
          svg.appendChild(link);
        }} else {{
          svg.appendChild(group);
        }}
      }});
    }});

    labelsOverlay.textContent = '';
    if (showRowLabels) {{
      labelsOverlay.setAttribute('viewBox', `0 0 ${{marginLeftFull}} ${{height}}`);
      labelsOverlay.setAttribute('width', marginLeftFull);
      labelsOverlay.setAttribute('height', height);
      labelsOverlay.style.display = '';
      labelsOverlay.appendChild(el('rect', {{
        x: 0, y: 0, width: marginLeftFull, height, fill: 'var(--surface-1)',
      }}));
      rows.forEach((v, i) => {{
        const y = marginTop + i * rowHeight + 40;
        const predicted = v === predictedVersion;
        const color = predicted ? 'var(--text-muted)' : colorFor(i);
        const rowLabel = el('text', {{
          class: 'row-label', x: marginLeftFull - rowLabelGapToAxis, y: y + 4, 'text-anchor': 'end', fill: color,
        }});
        rowLabel.textContent = rowLabels[i];
        labelsOverlay.appendChild(rowLabel);
      }});
    }} else {{
      labelsOverlay.style.display = 'none';
    }}
  }}

  function exportSvg() {{
    const clone = svg.cloneNode(true);
    clone.setAttribute('width', width);
    clone.setAttribute('height', height);
    clone.setAttribute('style', '--text-muted: #898781;');
    const style = document.createElementNS(NS, 'style');
    style.textContent = `
      text {{ fill: #0b0b0b; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }}
      .year-label {{ fill: #898781; font-size: 13px; }}
      .year-grid {{ stroke: #e1e0d9; stroke-width: 1; }}
      .month-label {{ fill: #898781; font-size: 9.5px; }}
      .month-grid {{ stroke: #e1e0d9; stroke-width: 0.5; }}
      .gap-line, .gap-tick {{ stroke-width: 1.4; opacity: 0.6; }}
      .gap-line {{ stroke-dasharray: 3 3; }}
      .gap-label {{ fill: #52514e; font-size: 10px; }}
      .row-line {{ stroke-width: 2; opacity: 0.55; }}
      .row-label {{ font-size: 14px; font-weight: 600; }}
      .point-label {{ fill: #52514e; font-size: 10.5px; }}
      .cross {{ stroke-width: 2.2; }}
      .hit {{ fill: transparent; }}
    `;
    clone.insertBefore(style, clone.firstChild);
    const bg = el('rect', {{ x: 0, y: 0, width, height, fill: '#fcfcfb' }});
    clone.insertBefore(bg, clone.firstChild);

    const svgStr = `<?xml version="1.0" encoding="UTF-8"?>\n`
      + new XMLSerializer().serializeToString(clone) + '\\n';
    const blob = new Blob([svgStr], {{ type: 'image/svg+xml' }});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const resolvedLang = lang || new Intl.DateTimeFormat().resolvedOptions().locale;
    a.download = `Debian from ${{realRows[0]}} to ${{predictedVersion}}, ${{width}} px, ${{resolvedLang}}.svg`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }}

  render();
  scrollWrap.scrollLeft = scrollWrap.scrollWidth;
  if (fitHeight) scrollWrap.scrollTop = scrollWrap.scrollHeight;
  if (params.has('export')) {{
    const widthParam = Number(params.get('width'));
    if (widthParam > 0) render(widthParam);
    exportSvg();
    if (widthParam > 0) render();
  }}
  let resizeTimer;
  window.addEventListener('resize', () => {{
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(render, 100);
  }});
}})();
</script>
</body>
</html>
"""


def main():
    data = json.loads(DATA_FILE.read_text())
    html = HTML_TEMPLATE.format(
        data_json=json.dumps(data),
        slots=json.dumps(SLOTS),
    )
    OUT_FILE.write_text(html)
    print(f"wrote {OUT_FILE}")


if __name__ == "__main__":
    sys.exit(main())
