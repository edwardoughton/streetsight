"""Check streetsight's predictions against photos labelled by hand.

    python validation/validate.py sites      # choose towers from OpenStreetMap that have Mapillary photos nearby
    python validation/validate.py run        # rank every photo at each tower and download a sample to label
    (open validation/work/label.html, label every photo, and save labels.csv into validation/work/)
    python validation/validate.py analyse    # compare the labels with the predictions; writes validation/work/report.md

Each tower contributes two kinds of photo. "pick" photos are the ones streetsight itself would download
(the best views with at least 25% of the tower predicted visible). "random" photos are drawn at random
from all the others, including views predicted to be hidden. The random photos are what let us check the
prediction in both directions, and they give a baseline: is a streetsight pick better than any nearby photo?

The labelling page is blind. It shows the photos in random order with no rank, score or prediction.
An arrow on the top edge marks where the tower should be across the frame, from the camera position and
heading alone, so the labeller knows which structure to look for.

Needs MAPILLARY_ACCESS_TOKEN. Only Mapillary is used, so the study costs nothing.
"""
import argparse
import json
import math
import random
import shutil
import sys
import time
import uuid
from pathlib import Path

import pandas as pd
import requests

import streetsight
from streetsight.mapillary import MapillaryClient
from streetsight.pipeline import _download, pick_spread

HERE = Path(__file__).parent
WORK = HERE / 'work'
SEED = 20261126

# Regions chosen to cover dense suburbs, rural valleys and two European cities with good Mapillary coverage.
REGIONS = {
    'dc_nova': (38.75, -77.45, 39.00, -76.90),           # Washington DC and Northern Virginia
    'rural_virginia': (38.30, -79.20, 39.10, -78.30),    # Shenandoah Valley
    'london': (51.40, -0.30, 51.60, 0.05),
    'utrecht': (51.95, 4.90, 52.20, 5.30),
}
SITES_PER_REGION = 10
MIN_PHOTOS = 15            # usable Mapillary photos within 300 m, so there is something to sample from
MIN_SPACING_M = 500        # one tower per cluster (antenna farms have several masts side by side)
DEFAULT_HEIGHT_M = 30      # used when OpenStreetMap has no height for the tower
N_PICK, N_RANDOM = 3, 3
OVERPASS = ['https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter']


def _height(tags):
    try:
        return float(str(tags.get('height', '')).replace('m', '').strip()), 'osm'
    except ValueError:
        return float(DEFAULT_HEIGHT_M), 'assumed'


def _distance_m(a, b):
    dy = (a[0] - b[0]) * 111320
    dx = (a[1] - b[1]) * 111320 * math.cos(math.radians(a[0]))
    return math.hypot(dx, dy)


def _overpass(region, query):
    """OpenStreetMap elements for one region, saved to work/osm_<region>.json so reruns do not ask again.
    The public servers are often busy, so each is tried a few times."""
    saved = WORK / f'osm_{region}.json'
    if saved.exists():
        return json.loads(saved.read_text())
    for attempt in range(6):
        url = OVERPASS[attempt % len(OVERPASS)]
        try:
            r = requests.post(url, data={'data': query}, headers={'User-Agent': 'streetsight-validation'},
                              timeout=180)
            r.raise_for_status()
            elements = r.json()['elements']
            WORK.mkdir(exist_ok=True)
            saved.write_text(json.dumps(elements))
            return elements
        except (requests.RequestException, ValueError) as exc:
            print(f'{region}: {url} failed ({exc}); trying again')
            time.sleep(10 * (attempt + 1))
    raise RuntimeError(f'OpenStreetMap could not be reached for {region}')


def pick_sites(args):
    """Towers from OpenStreetMap in each region, with a height tag where possible, kept only if Mapillary
    has enough photos within 300 m. Chosen in a fixed random order, so the list can be rebuilt."""
    client = MapillaryClient()
    path = WORK / 'sites.csv'
    rows = pd.read_csv(path).to_dict('records') if path.exists() else []
    for region, (s, w, n, e) in REGIONS.items():
        if any(r['region'] == region for r in rows):
            continue  # already chosen on an earlier run
        q = (f'[out:json][timeout:120];(nwr["tower:type"="communication"]({s},{w},{n},{e});'
             f'nwr["man_made"="communications_tower"]({s},{w},{n},{e}););out center tags;')
        towers = []
        for el in _overpass(region, q):
            c = el.get('center', el)
            h, src = _height(el.get('tags', {}))
            if 15 <= h <= 150:
                towers.append({'osm_id': f"{el['type']}/{el['id']}", 'lat': c['lat'], 'lon': c['lon'],
                               'target_height_m': h, 'height_source': src})
        rng = random.Random(f'{SEED}-{region}')
        rng.shuffle(towers)
        towers.sort(key=lambda t: t['height_source'] != 'osm')  # towers with a known height first
        kept = []
        for t in towers:
            if len(kept) == SITES_PER_REGION:
                break
            if any(_distance_m((t['lat'], t['lon']), (k['lat'], k['lon'])) < MIN_SPACING_M for k in kept):
                continue
            n_photos = len(client.views(t['lat'], t['lon'], 300))
            print(f"{region}: {t['osm_id']} has {n_photos} usable photos within 300 m")
            if n_photos >= MIN_PHOTOS:
                kept.append({**t, 'n_photos_300m': n_photos})
        print(f'{region}: kept {len(kept)} of {len(towers)} towers checked or available')
        for i, t in enumerate(kept, 1):
            rows.append({'site_id': f'{region}_{i:02d}', 'region': region, **t})
        WORK.mkdir(exist_ok=True)
        pd.DataFrame(rows).to_csv(path, index=False)  # saved after every region, so a rerun resumes
        time.sleep(2)  # be gentle with the Overpass server
    print(f'{len(rows)} sites written to {WORK / "sites.csv"}')


def run(args):
    sites = pd.read_csv(WORK / 'sites.csv')
    pred_path = WORK / 'predictions.csv'
    done = pd.read_csv(pred_path) if pred_path.exists() else pd.DataFrame(columns=['site_id'])
    (WORK / 'label_images').mkdir(parents=True, exist_ok=True)
    client = MapillaryClient()
    rows = done.to_dict('records')
    for s in sites.itertuples():
        if s.site_id in set(done.site_id):
            continue
        print(f'--- {s.site_id}')
        out = WORK / 'runs' / s.site_id
        res = streetsight.find_view(s.lat, s.lon, s.target_height_m, providers='mapillary', n_images=0,
                                    out_dir=out, cache_dir=WORK / 'cache', log=lambda *a: None)
        cands = res.candidates
        if not cands:
            print('no usable photos after line of sight; skipped')
            continue
        eligible = [p for p in cands if p['visible_fraction'] >= 0.25]
        picks = pick_spread(eligible, N_PICK, 15.0)
        chosen = {p['pano_id'] for p in picks}
        rest = [p for p in cands if p['pano_id'] not in chosen]
        rand = random.Random(f'{SEED}-{s.site_id}').sample(rest, min(N_RANDOM, len(rest)))
        for kind, group in (('pick', picks), ('random', rand)):
            _download(client, 'mapillary', group, out, s.target_height_m, 2.5, 10.0, lambda *a: None)
            for p in group:
                item = uuid.uuid4().hex[:10]
                shutil.copy(out / p['image'], WORK / 'label_images' / f'{item}.jpg')
                if p.get('is_pano'):
                    x = 0.5  # panoramas are cropped to face the target
                else:
                    half = math.radians(p['camera_fov'] / 2)
                    x = 0.5 + math.tan(math.radians(p['target_offset_deg'])) / (2 * math.tan(half))
                rows.append({'item': item, 'site_id': s.site_id, 'region': s.region, 'sample': kind,
                             'pano_id': p['pano_id'], 'rank': p['rank'], 'n_candidates': len(cands),
                             'distance_m': p['distance_m'], 'visible_fraction': p['visible_fraction'],
                             'visibility': p['visibility'], 'limiting_factor': p['limiting_factor'],
                             'is_pano': p['is_pano'], 'pano_date': p['pano_date'], 'copyright': p['copyright'],
                             'target_height_m': s.target_height_m, 'height_source': s.height_source,
                             'target_x': round(min(max(x, 0.0), 1.0), 3), 'image': (out / p['image']).relative_to(WORK).as_posix()})
        pd.DataFrame(rows).to_csv(pred_path, index=False)  # saved after every site, so a rerun resumes
    write_label_page(pd.DataFrame(rows))


def write_label_page(pred):
    items = pred[['item', 'target_x', 'target_height_m']].sample(frac=1, random_state=SEED)
    data = json.dumps(items.to_dict('records'))
    html = LABEL_PAGE.replace('__ITEMS__', data)
    (WORK / 'label.html').write_text(html, encoding='utf-8')
    print(f'{len(items)} photos to label: open {WORK / "label.html"}')


def analyse(args):
    pred = pd.read_csv(WORK / 'predictions.csv')
    labels = pd.read_csv(WORK / 'labels.csv')
    d = pred.merge(labels, on='item', how='inner')
    d = d[d.label != 'unclear']
    if d.empty:
        sys.exit('No labelled photos yet')
    d['seen'] = d.label.isin(['visible', 'partly'])
    d['predicted_seen'] = d.visible_fraction >= 0.25
    d['leaf_on'] = d.pano_date.astype(str).str[5:7].isin([f'{m:02d}' for m in range(5, 11)])

    def rate(x):
        return f'{x.mean():.0%} ({x.sum()}/{len(x)})' if len(x) else 'n/a'

    picks, rand = d[d['sample'] == 'pick'], d[d['sample'] == 'random']
    top = picks.sort_values('rank').groupby('site_id').head(1)
    lines = ['# streetsight validation', '',
             f'{d.site_id.nunique()} towers in {d.region.nunique()} regions, {len(d)} labelled photos '
             f'({(labels.label == "unclear").sum()} marked unclear and left out).', '',
             '## Does a streetsight pick show the tower?', '',
             f'- Top-ranked pick at each tower: {rate(top.seen)}',
             f'- Any streetsight pick: {rate(picks.seen)}',
             f'- Random nearby photo (the baseline): {rate(rand.seen)}', '',
             '## Is the visibility prediction right?', '',
             'Rows: prediction (at least 25% of the tower predicted visible, or not). Columns: label.', '',
             pd.crosstab(d.predicted_seen.map({True: 'predicted visible', False: 'predicted hidden'}),
                         d.label).to_markdown(), '',
             f'- Precision (predicted visible and the tower really shows): {rate(d[d.predicted_seen].seen)}',
             f'- Predicted hidden, but the tower shows anyway: {rate(d[~d.predicted_seen].seen)}', '',
             '## Where it goes wrong', '',
             'Share of photos predicted visible that really show the tower, by group.', '']
    pv = d[d.predicted_seen]
    for col, title in [('limiting_factor', 'What limits the view'), ('region', 'Region'),
                       ('leaf_on', 'Taken May to October (trees in leaf)'), ('is_pano', '360° panorama'),
                       ('height_source', 'Tower height from')]:
        lines += [f'**{title}**', '']
        lines += [f'- {k}: {rate(g.seen)}' for k, g in pv.groupby(col)]
        lines += ['']
    misses = pv[~pv.seen].sort_values(['site_id', 'rank'])
    lines += ['## Photos predicted visible that do not show the tower', '',
              misses[['site_id', 'rank', 'distance_m', 'visible_fraction', 'limiting_factor', 'pano_date',
                      'note' if 'note' in misses else 'label', 'image']].to_markdown(index=False)]
    (WORK / 'report.md').write_text('\n'.join(lines), encoding='utf-8')
    print('\n'.join(lines[:20]))
    print(f'... full report in {WORK / "report.md"}')


LABEL_PAGE = r'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>streetsight labelling</title>
<style>
body{font-family:"Times New Roman",Times,serif;margin:0;background:#f4f4f2;color:#191919}
header{padding:12px 20px;background:#fff;border-bottom:1px solid #ddd;display:flex;gap:20px;align-items:center}
main{max-width:1100px;margin:20px auto;text-align:center}
.frame{position:relative;display:inline-block}
.frame img{max-width:1000px;max-height:70vh;display:block}
.arrow{position:absolute;top:-22px;transform:translateX(-50%);font-size:22px;color:#c0392b}
button{font:inherit;font-size:17px;margin:6px;padding:8px 16px;border:1px solid #999;border-radius:6px;background:#fff;cursor:pointer}
button.on{background:#191919;color:#fff}
input{font:inherit;font-size:16px;width:420px;padding:6px}
.help{color:#666;font-size:15px}
</style></head><body>
<header><b>streetsight labelling</b><span id="count"></span>
<button onclick="save()">Save labels.csv</button>
<span class="help">Keys: 1 visible, 2 partly, 3 not visible, 4 unclear, arrows to move</span></header>
<main>
<p class="help">Is the tower in this photo? The red arrow marks where it should be across the frame
(<span id="h"></span> m tall). "Partly" means some of it shows, even just the top.</p>
<div class="frame"><div class="arrow" id="arrow">&#9660;</div><img id="img"></div>
<div>
<button data-l="visible">1 Visible</button><button data-l="partly">2 Partly</button>
<button data-l="not_visible">3 Not visible</button><button data-l="unclear">4 Unclear</button>
</div>
<div><input id="note" placeholder="optional note, e.g. wrong tower, blurred, facing away"></div>
<div><button onclick="go(-1)">&larr; Back</button><button onclick="go(1)">Next &rarr;</button></div>
</main>
<script>
const items = __ITEMS__;
const store = JSON.parse(localStorage.getItem('streetsight-labels') || '{}');
let i = items.findIndex(t => !store[t.item]); if (i < 0) i = 0;
function show() {
  const t = items[i], s = store[t.item] || {};
  document.getElementById('img').src = 'label_images/' + t.item + '.jpg';
  document.getElementById('arrow').style.left = (100 * t.target_x) + '%';
  document.getElementById('h').textContent = Math.round(t.target_height_m);
  document.getElementById('note').value = s.note || '';
  document.querySelectorAll('[data-l]').forEach(b => b.classList.toggle('on', b.dataset.l === s.label));
  const n = items.filter(t => store[t.item] && store[t.item].label).length;
  document.getElementById('count').textContent = `Photo ${i + 1} of ${items.length}, ${n} labelled`;
}
function label(l) {
  const t = items[i];
  store[t.item] = {label: l, note: document.getElementById('note').value};
  localStorage.setItem('streetsight-labels', JSON.stringify(store));
  go(1);
}
function go(k) { i = Math.min(Math.max(i + k, 0), items.length - 1); show(); }
function save() {
  const q = s => '"' + String(s || '').replace(/"/g, '""') + '"';
  const rows = ['item,label,note'].concat(items.filter(t => store[t.item])
    .map(t => [t.item, store[t.item].label, q(store[t.item].note)].join(',')));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.join('\n')], {type: 'text/csv'}));
  a.download = 'labels.csv'; a.click();
}
document.querySelectorAll('[data-l]').forEach(b => b.onclick = () => label(b.dataset.l));
document.getElementById('note').addEventListener('keydown', e => e.stopPropagation());
document.addEventListener('keydown', e => {
  const k = {'1': 'visible', '2': 'partly', '3': 'not_visible', '4': 'unclear'}[e.key];
  if (k) label(k); else if (e.key === 'ArrowRight') go(1); else if (e.key === 'ArrowLeft') go(-1);
});
show();
</script></body></html>
'''

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['sites', 'run', 'analyse'])
    a = ap.parse_args()
    {'sites': pick_sites, 'run': run, 'analyse': analyse}[a.step](a)
