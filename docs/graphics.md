# Graphics card images

`gpuqa` compares images drawn by graphics cards with correct ones. It is made for faults that people barely notice. It shares its verdicts, records and report page with the satellite tool, but has its own rules and limits.

This is a first version. It has not been tested on a card with faulty hardware.

## Use it

```powershell
.venv\Scripts\gpuqa check path\to\images --references path\to\correct
```

Both folders hold PNG files, and the folder names say where an image comes from:

| Folder | Layout |
| --- | --- |
| Correct images | `model\driver\scene.png` |
| Images to check | `model\driver\scene.png`, or `model\driver\card\scene.png` for several cards of one model |

Model, driver and scene names must be spelled the same in both. Results go to `out\<folder name>`: `report.html`, `summary.json`, and a record and a mask for each image. The exit codes are the same as for `eoqa check`.

## Rules

| Rule | Checks | Result |
| --- | --- | --- |
| G1 | The PNG file is complete and readable, with at most 8 bits per colour | `FAIL` if not |
| G2 | Share of pixels that differ from the correct image | `WARN` above 0.1%, never `FAIL` |

G2 needs a correct image of the same scene from the same card model:

| Correct image from | A pixel counts as changed above |
| --- | --- |
| Same model and driver | 2 levels out of 255 |
| Same model, another driver | 8 levels; the closest image is used, and the record names its driver |
| Another model, or none | G2 does not run, and the image goes to a person |

The limits are in [`default.toml`](../src/gpuqa/policies/default.toml). Use `--policy` for your own.

## Faults it catches

Each faulty image was compared with its correct version, as if both had the same driver.

| Images | Flagged |
| --- | --- |
| Wrong images caused by graphics drivers ([GraphicsFuzz](https://github.com/mc-imperial/shader-compiler-bugs), 27 pairs, 2 of them identical) | 27 of 27 |
| Rendering flaws such as bad shadows and jagged edges ([LocVis](https://doi.org/10.17863/CAM.21484)) | 177 of 179 |
| Of those, flaws that under 25% of people marked | 24 of 25 |

In LocVis, 15 to 20 people marked what they could see, with the correct image beside the faulty one. The limit of 2 levels was chosen on these same images, so 177 of 179 is an optimistic figure. With 8 levels, fixed beforehand, it was 166.

## False alarms

These images come from [ANGLE's public test archive](https://angle-gold.skia.org): one frame each from 38 Android games, drawn on real cards and accepted there as correct. Every flag is therefore a false alarm. The table shows the number of games flagged.

| Compared | Games | Above 8 levels | Above 2 levels |
| --- | --- | --- | --- |
| One NVIDIA card, Windows and Linux drivers | 36 | 0 | 0 |
| One Intel card, Windows and Linux drivers | 36 | 2 | 6 |
| Two Intel models, Windows | 36 | 0 | 5 |
| NVIDIA and AMD, Windows | 36 | 7 | 12 |

This is why the correct image must come from the same model, and why another driver gets the looser limit.

Searching for stripes and strips without a correct image, as the satellite rules R10 and R14 do, did not work here. On LocVis it flagged 103 faulty images and 104 correct ones. Rendered scenes are full of real straight edges.

## Limits

- **Two cards of one model were never compared.** How much healthy cards differ from each other is unknown, and it matters most for finding a faulty one.
- **No faulty hardware was tested.** The faults come from drivers, settings and rendering methods.
- **Small faults can pass in large images.** 0.1% of a 1920 x 1080 image is about 2,070 pixels, or a square of 45 x 45.
- **The scene must be exactly the same each time.** Animation, random effects or a clock on the screen count as changes.
- Transparency is ignored.

The test images are not in this repository, and the scripts behind these figures are not either. The game frames belong to the games' makers.
