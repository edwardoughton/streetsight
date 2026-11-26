# Validation

streetsight predicts which street photos show a target without looking at the photos. This folder checks those predictions against photos labelled by hand.

## Design

We take 40 communication towers from OpenStreetMap, 10 in each of four regions: Washington DC and Northern Virginia, the Shenandoah Valley in rural Virginia, London, and Utrecht. A tower is kept only if Mapillary has at least 15 usable photos within 300 m of it, and kept towers are at least 500 m apart. Where OpenStreetMap gives a height we use it, otherwise we assume 30 m. The towers are chosen in a fixed random order, so the list can be rebuilt.

At each tower, streetsight ranks every Mapillary photo. We then download two kinds of photo for labelling:

- the three photos streetsight would download itself (the best views with at least 25% of the tower predicted visible), and
- three photos drawn at random from all the others, including views predicted to be hidden.

The random photos matter. Without them we could only check whether streetsight's picks are right, not whether the views it rejects really are hidden. They also give a baseline: a pick should show the tower more often than any nearby photo does.

Labelling is blind. `label.html` shows the photos in random order with no rank, score or prediction. A red arrow on the top edge marks where the tower should be across the frame, worked out from the camera position and heading alone. Each photo gets one of four labels: visible, partly visible (any part of the tower, even just the top), not visible, or unclear.

## Running it

```bash
python validation/validate.py sites     # choose the towers (writes work/sites.csv)
python validation/validate.py run       # rank and download the photos (writes work/predictions.csv and work/label.html)
```

Open `work/label.html` in a browser and label every photo. Keys 1 to 4 set the label, and the arrow keys move between photos. Labels are kept in the browser as you go, so the work can be split across sittings. When done, click "Save labels.csv" and move the file into `work/`. Then:

```bash
python validation/validate.py analyse   # writes work/report.md
```

## What the report measures

- How often the top-ranked pick at each tower shows it, compared with a random nearby photo.
- Precision: of the photos predicted visible, how many really show the tower.
- How often a photo predicted hidden shows the tower anyway.
- Where the misses come from, split by what limits the view, region, season (trees in leaf or not), panorama or ordinary photo, and whether the tower height was known.

The downloaded data and photos stay out of git. `sites.csv`, `predictions.csv`, `labels.csv` and `report.md` are kept, so the result can be checked and rerun.
