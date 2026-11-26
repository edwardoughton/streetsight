"""End-to-end check against the live data sources, using the example in the README.

These tests download real data (Overture, canopy height, terrain, Mapillary), so they are slow and need
MAPILLARY_ACCESS_TOKEN. They are skipped by a plain `pytest`. Run them with `pytest -m live`.
The live-data workflow runs them once a week, so a change in any data source shows up there first.
"""
import os

import pytest

import streetsight

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not os.environ.get('MAPILLARY_ACCESS_TOKEN'), reason='needs MAPILLARY_ACCESS_TOKEN'),
]

# The 35 m monopole in Fairfax, Virginia used in the README. 68 Mapillary photos within 300 m in November 2026.
LAT, LON, HEIGHT = 38.828259, -77.364264, 35
README_PHOTO = '315405113325969'


@pytest.fixture(scope='module')
def run(tmp_path_factory):
    root = tmp_path_factory.mktemp('live')
    return streetsight.find_view(LAT, LON, HEIGHT, providers='mapillary', n_images=2,
                                 out_dir=root / 'run', cache_dir=root / 'cache', log=lambda *a: None)


def test_every_data_source_answers(run):
    t = run.target
    assert t['terrain'] == 'usgs_3dep_13', 'USGS 3DEP terrain should cover Virginia'
    assert t['ground_elevation_m'] is not None and 80 < t['ground_elevation_m'] < 150
    assert t['canopy'] == 'meta_wri_1m'
    heights = t['building_height_sources']
    assert sum(heights.values()) > 0, 'no Overture buildings returned'
    for f in ['canopy_height.tif', 'terrain.tif', 'results.gpkg', 'candidates.csv', 'result.json']:
        assert (run.out_dir / f).stat().st_size > 0, f


def test_mapillary_search_finds_the_known_photos(run):
    # Photos are only ever added or removed in small numbers, so a big drop means the search has broken.
    assert len(run.candidates) >= 40
    ids = {str(p['pano_id']) for p in run.candidates}
    assert README_PHOTO in ids, 'the README photo is no longer returned by the Mapillary search'


def test_line_of_sight_is_sensible(run):
    by_id = {str(p['pano_id']): p for p in run.candidates}
    photo = by_id[README_PHOTO]
    assert 100 < photo['distance_m'] < 120
    assert photo['visible_fraction'] > 0.8
    assert any(p['limiting_factor'] == 'canopy' for p in run.candidates), 'trees should block some views here'
    assert all(0 <= p['visible_fraction'] <= 1 for p in run.candidates)


def test_images_download(run):
    assert len(run.images) == 2
    for im in run.images:
        assert (run.out_dir / im['image']).stat().st_size > 20_000
        assert im['visible_fraction'] >= 0.25
