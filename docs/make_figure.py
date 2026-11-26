"""Draw the README figure from one streetsight run.

The left panel maps every camera position, coloured by what limits its view of the target.
The right panel shows one sight line from the side, with the ground, trees and buildings along it.

    python docs/make_figure.py RUN_DIR OUT_PNG [PROFILE_PANO_ID] [PHOTO_PANO_ID]

The README figure came from:

    streetsight 38.828259 -77.364264 35 --providers mapillary
    python docs/make_figure.py <run folder> docs/images/how_it_works.png 823379661604690 315405113325969
"""
import json
import sys

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import rasterio
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from pyproj import Transformer
from shapely.geometry import LineString, Point

from streetsight.terrain import Ground

run, out_png = sys.argv[1], sys.argv[2]
pick = sys.argv[3] if len(sys.argv) > 3 else None
photo = sys.argv[4] if len(sys.argv) > 4 else None

INK, INK2, GRID = '#191919', '#666666', '#e6e6e6'
COL = {'none': '#257de0', 'building': '#f47230', 'canopy': '#00b894'}
LABEL = {'none': 'Clear view', 'building': 'Blocked by a building', 'canopy': 'Blocked by trees'}
CANOPY_FILL, BUILDING_FILL, ROAD = '#cfe8d2', '#c9c9c9', '#b5b5b5'
CAMERA_H = 2.5

plt.rcParams.update({'font.family': 'Times New Roman', 'mathtext.fontset': 'stix', 'font.size': 10, 'text.color': INK,
                     'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2,
                     'axes.edgecolor': GRID})

gpkg = f'{run}/results.gpkg'
target = gpd.read_file(gpkg, layer='target')
tlat, tlon, th = float(target.lat[0]), float(target.lon[0]), float(target.height_m[0])
utm = target.estimate_utm_crs()
tp = target.to_crs(utm).geometry.iloc[0]
area = gpd.read_file(gpkg, layer='search_area').to_crs(utm)
bld = gpd.read_file(gpkg, layer='buildings').to_crs(utm)
roads = gpd.read_file(gpkg, layer='roads').to_crs(utm)
cand = pd.read_csv(f'{run}/candidates.csv')
cams = gpd.GeoDataFrame(cand, geometry=gpd.points_from_xy(cand.lon, cand.lat), crs=4326).to_crs(utm)
ground = Ground(f'{run}/terrain.tif')
z_target = float(ground([tlon], [tlat])[0])

fig = plt.figure(figsize=(11, 5.2), dpi=160)
gs = fig.add_gridspec(1, 2, width_ratios=[1, 1.25], wspace=0.12)
ax, bx = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])

# ---- map -------------------------------------------------------------------
R = float(area.geometry.iloc[0].bounds[2] - tp.x) + 10
with rasterio.open(f'{run}/canopy_height.tif') as ds:
    chm = ds.read(1).astype(float)
    chm[chm >= 255] = 0
    to_u = Transformer.from_crs(ds.crs, utm, always_xy=True)
    xs, ys = to_u.transform(*ds.xy(np.arange(ds.height)[:, None].repeat(ds.width, 1),
                                   np.arange(ds.width)[None, :].repeat(ds.height, 0)))
xs, ys = np.asarray(xs).reshape(chm.shape), np.asarray(ys).reshape(chm.shape)
ax.contourf(xs - tp.x, ys - tp.y, chm > 3, levels=[0.5, 1.5], colors=[CANOPY_FILL])
roads.translate(-tp.x, -tp.y).plot(ax=ax, color=ROAD, linewidth=0.7, zorder=1)
bld.translate(-tp.x, -tp.y).plot(ax=ax, color=BUILDING_FILL, edgecolor='#8a8a8a', linewidth=0.5, zorder=2)
area.boundary.translate(-tp.x, -tp.y).plot(ax=ax, color=INK2, linewidth=0.6, linestyle=(0, (3, 3)), zorder=2)

cams['x'], cams['y'] = cams.geometry.x - tp.x, cams.geometry.y - tp.y
cams = cams.sort_values('visible_fraction')  # draw the best views on top
for cause in ['canopy', 'building', 'none']:
    sub = cams[cams.limiting_factor == cause]
    full = sub[sub.visible_fraction <= 0]
    part = sub[sub.visible_fraction > 0]
    ax.scatter(full.x, full.y, s=14, facecolors='white', edgecolors=COL[cause], linewidths=0.9, zorder=3)
    ax.scatter(part.x, part.y, s=16, color=COL[cause], edgecolors='white', linewidths=0.5, zorder=4)

if pick is None:
    pool = cand[(cand.visibility == 'partly_hidden_by_building')]
    pick = pool.sort_values('distance_m').iloc[len(pool) // 2].pano_id if len(pool) else cand.iloc[0].pano_id
row = cams[cams.pano_id.astype(str) == str(pick)].iloc[0]
ax.plot([row.x, 0], [row.y, 0], color=INK, linewidth=1.2, zorder=5)
ax.scatter([row.x], [row.y], s=60, marker='o', color=COL[row.limiting_factor], edgecolors=INK, linewidths=1.2, zorder=6)
box = dict(boxstyle='round,pad=0.2', fc='white', ec='none', alpha=0.85)
ax.annotate('sight line\nshown in B', (row.x, row.y), xytext=(10, -4), textcoords='offset points', fontsize=8, color=INK,
            bbox=box, zorder=8)
if photo is not None:
    ph = cams[cams.pano_id.astype(str) == str(photo)].iloc[0]
    wedges = gpd.read_file(gpkg, layer='view_wedges')
    wedge = wedges[wedges.pano_id.astype(str) == str(photo)]
    if len(wedge):  # what the photo's frame takes in, from the camera towards the target
        wedge.to_crs(utm).translate(-tp.x, -tp.y).plot(ax=ax, facecolor=INK, alpha=0.18, edgecolor=INK,
                                                         linewidth=0.8, zorder=4)
    ax.scatter([ph.x], [ph.y], s=90, marker='s', color=COL[ph.limiting_factor], edgecolors=INK, linewidths=1.4, zorder=6)
    ax.annotate(f'camera for the photo\n{ph.distance_m:.0f} m from the tower,\n'
                f'{ph.visible_fraction:.0%} of it predicted visible',
                (ph.x, ph.y), xytext=(-10, -6), textcoords='offset points', ha='right', va='top', ma='left', fontsize=8,
                color=INK, bbox=box, zorder=8)
ax.scatter([0], [0], s=150, marker='*', color=INK, edgecolors='white', linewidths=0.8, zorder=7)
ax.annotate(f'target ({th:.0f} m)', (0, 0), xytext=(7, 5), textcoords='offset points', fontsize=8, color=INK)

ax.set_xlim(-R, R); ax.set_ylim(-R, R); ax.set_aspect('equal')
ax.set_xticks([]); ax.set_yticks([])
for s in ax.spines.values():
    s.set_visible(False)
ax.plot([-R + 15, -R + 115], [-R + 15, -R + 15], color=INK, linewidth=1.5)
ax.text(-R + 65, -R + 22, '100 m', ha='center', fontsize=8)
n = len(cams)
title_a = f'{n:,} Mapillary photo positions within {R - 10:.0f} m'

handles = [Line2D([], [], marker='o', linestyle='', markersize=6, color=COL[c], label=LABEL[c]) for c in ['none', 'building', 'canopy']]
handles += [Line2D([], [], marker='o', linestyle='', markersize=6, markerfacecolor=INK2, markeredgecolor=INK2, label='filled: target at least partly visible'),
            Line2D([], [], marker='o', linestyle='', markersize=6, markerfacecolor='white', markeredgecolor=INK2, label='hollow: target hidden'),
            Rectangle((0, 0), 1, 1, color=BUILDING_FILL, label='building'), Rectangle((0, 0), 1, 1, color=CANOPY_FILL, label='tree canopy'),
            Rectangle((0, 0), 1, 1, facecolor=INK, alpha=0.18, edgecolor=INK, label="photo's field of view")]
ax.legend(handles=handles, loc='upper left', bbox_to_anchor=(0, -0.01), ncol=2, frameon=False, fontsize=8, handletextpad=0.3, columnspacing=1.2)

# ---- profile ---------------------------------------------------------------
D = float(row.distance_m)
t = np.linspace(0, 1, int(D) + 1)
lats, lons = row.lat + (tlat - row.lat) * t, row.lon + (tlon - row.lon) * t
d = t * D
go = ground(lons, lats) - z_target
go = np.where(np.isfinite(go), go, 0.0)
with rasterio.open(f'{run}/canopy_height.tif') as ds:
    tr = Transformer.from_crs('EPSG:4326', ds.crs, always_xy=True)
    c_, r_ = ~ds.transform * tr.transform(lons, lats)
    r_, c_ = np.floor(r_).astype(int), np.floor(c_).astype(int)
    ok = (r_ >= 0) & (r_ < chm.shape[0]) & (c_ >= 0) & (c_ < chm.shape[1])
    h = np.zeros_like(d)
    h[ok] = chm[r_[ok], c_[ok]]

bx.fill_between(d, go.min() - 3, go, color='#e9e4dc', zorder=1)
bx.plot(d, go, color='#9c8f7a', linewidth=1, zorder=2)
bx.fill_between(d, go, go + h, where=h > 0, color=CANOPY_FILL, edgecolor='none', zorder=2, step='mid')

cam_xy = Point(row.geometry.x, row.geometry.y)
line = LineString([cam_xy, tp])
for i in bld.sindex.query(line, predicate='intersects'):
    poly = bld.geometry.iloc[i]
    if poly.contains(cam_xy):
        continue
    hit = line.intersection(poly)
    for g in getattr(hit, 'geoms', [hit]):
        ds_ = [line.project(Point(c)) for c in g.coords]
        a, b = min(ds_), max(ds_)
        base = float(np.interp((a + b) / 2, d, go))
        bx.add_patch(Rectangle((a, base), max(b - a, 1.5), float(bld.height_used_m.iloc[i]),
                               facecolor=BUILDING_FILL, edgecolor='#8a8a8a', linewidth=0.6, zorder=3))

cam_z = go[0] + CAMERA_H
va = float(row.visible_above_m)
bx.add_patch(Rectangle((D - 1.5, 0), 3, va, facecolor='white', edgecolor=INK, hatch='////', zorder=4, linewidth=0.8))
bx.add_patch(Rectangle((D - 1.5, va), 3, th - va, facecolor=INK, edgecolor=INK, zorder=4, linewidth=0.8))
bx.plot([0, D], [cam_z, va], color=COL[row.limiting_factor], linewidth=1.4, zorder=5)
bx.plot([0, D], [cam_z, th], color=INK2, linewidth=0.8, linestyle=(0, (3, 2)), zorder=5)
bx.scatter([0], [cam_z], s=50, color=COL[row.limiting_factor], edgecolors=INK, linewidths=1.2, zorder=6)
bx.annotate('camera', (0, cam_z), xytext=(4, -14), textcoords='offset points', fontsize=8)
bx.annotate(f'{row.visible_fraction:.0%} of target\npredicted visible', (D, (va + th) / 2), xytext=(-8, 0),
            textcoords='offset points', ha='right', va='center', fontsize=8)
if va > 0:
    bx.annotate(f'hidden below {va:.0f} m', (D, va / 2), xytext=(-8, 0), textcoords='offset points',
                ha='right', va='center', fontsize=8, color=INK2, bbox=box)
worst = float(row.canopy_worst_at_m) if row.limiting_factor == 'canopy' and pd.notna(row.canopy_worst_at_m) else None
if worst is not None:
    top = float(np.interp(worst, d, go + h))
    bx.annotate('tree that limits\nthe view', (worst, top), xytext=(0, 34), textcoords='offset points', ha='center',
                fontsize=8, color=INK, arrowprops=dict(arrowstyle='-', color=INK2, linewidth=0.8))

bx.set_xlim(-D * 0.03, D * 1.04)
bx.set_ylim(min(go.min() - 2, -2), max(th, (go + h).max()) + 2)
bx.set_box_aspect(1 / 1.25)  # same height as the square map, so the titles line up
bx.set_xlabel('distance from camera (m)')
bx.set_ylabel('height above target base (m)')
bx.yaxis.set_label_position('right'); bx.yaxis.tick_right()
bx.grid(axis='y', color=GRID, linewidth=0.6); bx.set_axisbelow(True)
for s in ['top', 'left']:
    bx.spines[s].set_visible(False)
title_b = f'One sight line, {D:.0f} m: {LABEL[row.limiting_factor].lower()}'

for a, letter, title in ((ax, 'A', title_a), (bx, 'B', title_b)):
    a.text(0, 1.03, letter, transform=a.transAxes, fontsize=15, fontweight='bold', ha='left', va='baseline')
    a.annotate(title, (0, 1.03), xycoords='axes fraction', xytext=(16, 0), textcoords='offset points',
               fontsize=11, color=INK, ha='left', va='baseline')
fig.savefig(out_png, bbox_inches='tight', facecolor='white')
print('picked', pick, row.visibility, row.visible_fraction, D)
