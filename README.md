# streetsight

Wouldn't it be nice to have an actual street image of something you're interested in?

The aim of streetsight is to help us optimize the probability of getting a low cost image for a target of interest, accounting for image availability and line of sight blockages (from buildings, trees, etc.).

Give streetsight your target's coordinates and it downloads the street images most likely to show it. You can also provide an expected height for your target. I built this package to preference using free [Mapillary](https://www.mapillary.com/) imagery first, and if this isn't available, it can use Google Street View as a backup option.

You can use streetsight anywhere in the world, as every data source is global, read remotely a small window at a time, and needs no account (except for your Mapillary token and Google Street View API key). For now, I do use a higher resolution terrain model for the USA.

```python
import streetsight

result = streetsight.find_view(38.828259, -77.364264, 35)   # latitude, longitude, height in metres
print(result)            # N images (by provider); best: <source> <id> at <distance> m, <share> predicted visible
result.images            # downloaded views, best first, each with its predicted visibility
result.candidates        # every camera position found, ranked

summary = streetsight.find_views("sites.csv")    # columns lat, lon, and optionally site_id, target_height_m
```

From a terminal:
- one site: `streetsight 38.828259 -77.364264 35`
- many sites: `streetsight --sites sites.csv --max-google-images 200`
- Mapillary only (no Google costs): add `--providers mapillary`
- rank camera positions without downloading: add `--images 0`

streetsight predicts what each camera can see, without looking at the images. The only caveat is that a view it ranks highly can still miss the target if the map data is out of date or the target's coordinates are off.

Here is what that example returns. The target is a 35 m monopole in Fairfax, Virginia, about 5 km west of George Mason University. streetsight found 68 Mapillary photos within 300 m of it. This is one of them, taken 110 m from the tower, with 92% of the tower predicted visible above a low building in between.

![A cell tower monopole beside a car park in Fairfax, Virginia](https://raw.githubusercontent.com/edwardoughton/streetsight/main/docs/images/example_photo.jpg)

*Photo by clementmap on [Mapillary](https://www.mapillary.com/app/?pKey=315405113325969), December 2019, CC BY-SA 4.0.*

## Install

```bash
pip install streetsight
```

Credentials are read from environment variables:

| Variable | Needed for |
|---|---|
| `MAPILLARY_ACCESS_TOKEN` | Mapillary (free, just create a client token at mapillary.com/dashboard/developers) |
| `GOOGLE_MAPS_API_KEY` | Google Street View (Street View Static API enabled, images are billed beyond ~5k/month) |

A provider without credentials is skipped with a message. On Windows, a Mapillary token set with `[Environment]::SetEnvironmentVariable(..., 'User')` is picked up even in shells opened before it was set.

## How it works

The figure below shows the same example. Panel A maps every Mapillary photo position within 300 m of the tower, coloured by what limits its view. The square marks where the photo above was taken, and the grey wedge shows what the photo takes in. Most cameras to the north look through trees. Panel B takes one of those sight lines and shows it from the side. A 10 m tree about 150 m from the camera hides the bottom 14 m of the tower, so 59% of it is predicted visible.

![Map of camera positions around the tower, and the side profile of one sight line](https://raw.githubusercontent.com/edwardoughton/streetsight/main/docs/images/how_it_works.png)

First, streetsight downloads the buildings, trees, terrain and roads around the target, all in parallel.

| Layer | Source | Resolution | Coverage |
|---|---|---|---|
| Building footprints | Overture buildings (OpenStreetMap, Microsoft and Google footprints, and others) | per building | global |
| Building heights | Overture `height`, else `num_floors` × 3 m, else the GHS-BUILT-H average building height of the surrounding 100 m cell, else 5 m | per building / 100 m | global |
| Trees | Meta/WRI canopy height | 1 m | global |
| Terrain (bare earth) | USGS 3DEP where available, else GEDTM30 | 10 m / 30 m | US / global except Antarctica |
| Roads | Overture transportation segments | per segment | global |

For each camera position, it then works out how far up the target the view clears buildings, trees and the ground. That gives the fraction of the target predicted visible. Heights are measured from the ground at the target's base, so a camera on a hill above the target, or in a dip below it, is handled. Each view gets a score that combines visibility with distance (closer is better, scaled to the target's height), and the views are ranked by that score. If you give a `built_date`, images taken before it count for less.

Mapillary is searched first. One query returns every image within `radius_m`. The 360° panoramas are cropped locally to a view aimed at the target. Ordinary photos are kept only if the target falls inside their field of view, and they are used as taken, with `target_offset_deg` recording where in the frame the target should be. The best views with at least `min_visible_fraction` of the target predicted visible are downloaded. They must be at least `min_separation_m` apart, because neighbouring frames from one sequence share the same obstructions.

Google Street View is only used if Mapillary found fewer than `n_images`. streetsight samples points every `road_spacing_m` along the roads and scores them locally before asking Google anything. It then queries Street View metadata at the best points only (`search="ranked"`). Those queries are free but count against your quota. The best panoramas fill whatever places are left.

Finally, pitch and field of view are set so the visible part of the target fits in the frame. Close views are widened to allow for `position_uncertainty_m` of error in the target coordinates.

## Parameters

| Parameter | Default | Meaning |
|---|---|---|
| `target_height_m` | 30 | Target height above ground (third positional argument) |
| `n_images` | 3 | Images to download (0 ranks camera positions only) |
| `min_visible_fraction` | 0.25 | Download only views with at least this fraction of the target predicted visible |
| `providers` | `("mapillary", "google")` | Imagery sources, in order of preference |
| `max_google_images` | none | Cap on billed Google images for the call |
| `site_id` | none | Run folder name. Without it, a timestamp and the coordinates are used |
| `radius_m` | 300 | Largest camera-to-target distance searched |
| `built_date` | none | Construction date, if known. Images taken before it are given less weight |
| `position_uncertainty_m` | 10 | Possible error in the target coordinates, used to widen close views |
| `min_separation_m` | 15 | Mapillary: minimum distance between downloaded images |
| `road_spacing_m` | 30 | Google: spacing of candidate points along roads |
| `search` | `"ranked"` | Google: `"ranked"` queries the best points first, and `"exhaustive"` queries every point |
| `max_metadata_queries` | 60 | Google: cap on metadata requests per site |
| `use_buildings`, `use_canopy`, `use_terrain` | True | Turn individual data sources off |
| `terrain_source` | `"auto"` | `"auto"` (3DEP in the US, else GEDTM30), `"3dep"` or `"gedtm30"` |
| `use_ghs_heights` | True | Fill missing building heights from GHS-BUILT-H |
| `out_dir` | `./streetsight_runs/<site_id>` | Run folder |
| `cache_dir` | your user cache folder | Downloaded Overture data |

## Batch runs

`find_views(sites, ...)` accepts a CSV path, a DataFrame or a list of dicts, with columns `lat`/`lon` (or `latitude`/`longitude`) and optionally `site_id` (or `id`) and `target_height_m` (or `height`). Per-site columns override keyword arguments: `target_height_m`, `built_date`, `radius_m`, `n_images`, `min_visible_fraction` and `position_uncertainty_m`.

Each site gets its own run folder. The parent folder also gets `summary.csv` (one row per site: images found per provider, and the best view) and `summary.gpkg` (layers `sites`, `best_cameras` and `best_sight_lines`).

Re-running a batch skips sites that already have their images. Images already on disk are never downloaded again. `max_google_images_total` (`--max-google-images` with `--sites`) caps billed Google images across the batch. Once it is used up, the remaining sites still get Mapillary images. A Google key or quota error, or a refused Mapillary token, stops the batch. Any other error is written to that site's `error.txt` and the batch continues.

## Run folder

- `images/`: the downloaded views. Google images are named `rank01_<distance>m_h<heading>_<pano>.jpg`, and Mapillary images start with `mly_`.
- `results.gpkg` (open in QGIS): `target`, `search_area`, `sample_points` (Google road points, with predicted score and query order), `panoramas` (every camera position, ranked and scored), `sight_lines`, `view_wedges`, `roads`, `buildings`
- `canopy_height.tif`, `terrain.tif`: the clips used for the line of sight check
- `candidates.csv`, `result.json`: every number behind the ranking, the data sources used, and the downloaded images
- `requests.csv`: every request, with keys and tokens removed
- `index.html`: contact sheet of the downloaded images

## Where files go

| What | Default | Override |
|---|---|---|
| Run folders | `./streetsight_runs` | `out_dir=`, or `STREETSIGHT_RUNS` |
| Download cache | your user cache folder (`~/.cache/streetsight`, `%LOCALAPPDATA%\streetsight\Cache`) | `cache_dir=`, or `STREETSIGHT_CACHE` |

`STREETSIGHT_DATA=<folder>` puts both in one project folder: `<folder>/cache` and `<folder>/streetsight_runs`.

## Limits

Visibility is predicted from map data. streetsight never looks at the images themselves, so treat its ranking as a good first guess.

Outside North America and Europe, most buildings have no Overture height or floor count. These get the GHS-BUILT-H average for their 100 m cell, which dates from 2018. A tall building in a low-rise area will be underestimated, and anything built recently is missing.

Trees are treated as solid, but their effect counts for less in the score. The canopy data comes from imagery taken around 2018 to 2020, and it underestimates tall single trees. Street trees right beside the camera are the usual problem.

The terrain models (10 m in the US, 30 m elsewhere) smooth out narrow features such as embankments and cuttings. The 20 m nearest each end of the sight line is ignored.

Walls, noise barriers, bridges, signs and vehicles are not modelled at all.

Mapillary photos are contributed by users, and some are blurred or point the wrong way. Panoramas are cropped on the assumption that their middle column faces Mapillary's computed compass angle.

The Google metadata API returns only the nearest panorama to each sample point, so a quiet side road can be missed.

## Data, licences and terms

| Source | Licence or terms |
|---|---|
| Overture buildings and transportation | ODbL and other open licences (see the Overture attribution guidance) |
| Meta/WRI canopy height (Tolan et al. 2024) | CC BY 4.0 |
| GHS-BUILT-H R2023A, European Commission JRC | CC BY 4.0 |
| GEDTM30 v1.2, OpenGeoHub (Ho et al. 2025) | CC BY 4.0 |
| USGS 3DEP elevation | US public domain |
| Mapillary imagery | CC BY-SA 4.0. Credit Mapillary and the contributor (recorded in `copyright`) |
| Example photo in this README (`docs/images/example_photo.jpg`) | CC BY-SA 4.0, clementmap on Mapillary |
| Google Street View | Google Maps Platform Terms |

Google's terms limit caching Street View content. Check your agreement before keeping Google images long-term.

## Testing

There are three levels of testing, and they answer different questions.

The unit tests check that the code follows its own logic. Each one builds a small case where the answer is known, such as a tree halfway between camera and tower, or a ridge that hides the bottom of it. They never touch the network, so they are fast, and GitHub runs them on Windows, macOS and Linux on every push.

```bash
pip install -e ".[test]"
pytest
```

The live tests run the Fairfax example above against the real data sources, and check that each source still answers and the results are still sensible. They catch a change in Overture, Mapillary or the canopy and terrain data before users do. They need `MAPILLARY_ACCESS_TOKEN`, and GitHub runs them once a week.

```bash
pytest -m live
```

Neither of these shows that the predictions are right. For that, [validation/](https://github.com/edwardoughton/streetsight/tree/main/validation) compares streetsight's predictions with photos labelled by hand at 40 towers in four regions.

## Releases

Releases are published to PyPI by a GitHub workflow when a GitHub release is published. See `CHANGELOG.md` for changes between versions.
