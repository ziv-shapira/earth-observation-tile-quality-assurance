# PRD: Earth observation data QA tool

29 December 2026

The tool gives every satellite tile in a batch one verdict, `PASS`, `WARN` or `FAIL`, with the reason and a full provenance record. Bad tiles are stopped before they reach model training or reports.

**Built so far:** F1–F9. F10–F12 are not built. The success metrics have not been measured on labelled real tiles. See the [accuracy on simulated tiles](accuracy.md).

## Problem and users

Teams that feed satellite tiles into models find bad tiles late, by hand, or not at all. Clouds, gaps, saturation and misalignment then contaminate training data and reports.

- **Primary user:** a data engineer who loads tiles into a pipeline and needs an automatic gate.
- **Secondary user:** a reviewer who settles `WARN` tiles.
- **Later:** analysts in agriculture, infrastructure and insurance.

The tool judges whether a tile is fit for use. It does not interpret what the image shows.

## Scope

The MVP covers one data product, one pilot region and batch runs.

| Area | MVP | Later |
| --- | --- | --- |
| Data | NASA HLS v2.0 surface reflectance, 30 m | 10 m Sentinel-2, SAR, environmental data |
| Interface | CLI, then API and webhook | Streaming |
| Action | Flag, block, explain | Repair or gap-fill pixels |
| Detection | Deterministic rules | A model, only if it beats the rules on the test set |
| Review | One screen for `WARN` tiles | User management, custom reports |

Move to 10 m only if the pilot customer’s smallest objects are 50–150 m wide, or boundaries must be finer than 30 m.

## Requirements

P0 is needed for the first usable release, P1 for the pilot.

| ID | Requirement | Priority | Accepted when |
| --- | --- | --- | --- |
| F1 | Read a folder of HLS granules, one GeoTIFF per band | P0 | Every granule gets a verdict; one unreadable file does not stop the batch |
| F2 | Read thresholds from a versioned policy file | P0 | An invalid policy stops the run before any tile is read |
| F3 | Run rules R1–R7 | P0 | Each rule has pass, warn and fail tests |
| F4 | Write one JSON record per tile | P0 | It holds status, score, reasons, measured values and thresholds |
| F5 | Write a reason mask per tile | P0 | One bit per reason, on the same grid as the source |
| F6 | Record provenance | P0 | Input and mask hashes, policy, rules version and run time are present |
| F7 | Block bad batches | P0 | The exit code is non-zero when any tile fails |
| F8 | Write a batch summary as GeoJSON | P0 | Every tile with a readable grid has a footprint and a status |
| F9 | Run rules R8–R14 | P1 | Each rule has tests; missing baseline gives `NOT_RUN` |
| F10 | Review screen for `WARN` tiles | P1 | Source and mask sit side by side; the decision is saved to the record |
| F11 | API and webhook | P1 | A customer pipeline stops on a failed batch |
| F12 | Limit checks to an area of interest | P1 | Percentages count only pixels inside the area |

The CLI also has a `demo` command, which checks simulated tiles and opens the report. It uses the built-in policy, and so does `check` unless another is given.

## Quality rules

The most severe rule result sets the tile’s status. All thresholds are starting proposals, set in the policy file and calibrated on labelled tiles.

| Rule | Checks | `WARN` | `FAIL` |
| --- | --- | --- | --- |
| R1 | Files and metadata | Optional field missing | Required band or field missing, or unreadable file |
| R2 | Projection and grid | – | Not UTM, wrong resolution, wrong zone, or bands disagree |
| R3 | Missing pixels | Over 5% | Over 30%, or over 90% for Landsat |
| R4 | Clear pixels with impossible reflectance | Over 0.1% | Over 1% |
| R5 | Saturated pixels | Over 0.5% | Over 5% |
| R6 | Cloud and cloud shadow | Over 20% | Over 60% |
| R7 | Duplicates | Same content as another tile | Same ID, different content |
| R8 | Shift of the image against earlier tiles | Over 0.5 pixel | Over 1 pixel |
| R9 | Greenness outside its usual range for the season | Over 10% of vegetated land | – |
| R10 | Stripes: bands of 1–5 rows or columns brighter or darker than the land on both sides | Over 2% of rows or columns | – |
| R11 | Zeros in every band, not marked as missing | Over 0.1% | Over 5% |
| R12 | Zeros in some bands only, in solid patches | Over 0.1% | Over 5% |
| R13 | Order of the bands' brightness, to find swapped bands | Unlikely on over 50% of clear land | – |
| R14 | One long strip darker or brighter than the land on both sides | Over 60% agreement along its edges | – |

- **Landsat has its own R3 limit.** Its path often covers only part of a tile, so partly covered tiles go to a person and only nearly empty ones are blocked.
- **R8 compares fixed edges,** such as roads and field borders, in the red and near-infrared bands. It needs at least three earlier tiles, from any time of year, and enough clear land.
- **R9 judges vegetated land only.** Land counts if its greenness (NDVI) reaches 0.3 in this tile or an earlier one. R9 needs at least three earlier years and ignores patches less than 3 pixels (90 m) across.
- **R12 counts only patches of at least 3 x 3 pixels (90 m).** Scattered zeros are normal over dark water. Lost lines one or two pixels wide are therefore missed.
- **R14 looks for two long, parallel edges,** tilted by up to 15 degrees, where brightness jumps and jumps back. It marks the strip in the mask. Faint strips over farmland are missed.
- **R13 compares bands with each other.** On land, blue is darker than green and near infrared is brighter than red, for example. The reason lists every pair of bands that would fix the order if swapped back. It leaves out water and snow.
- **R9, R10, R13 and R14 never fail a tile alone.** Floods, fires and harvests are real change, and unusual land can have unusual colours, so a person decides.
- **A rule that cannot run** is recorded as `NOT_RUN` with the reason. If the policy requires it, the tile is at least `WARN`.
- **The score (0–100)** is the share of usable pixels. It ranks tiles and never sets the status. It is 0 when R1 or R2 fails.

## Second use case: graphics card images

The repository holds a second tool, `gpuqa`, for images drawn by graphics cards. This document covers the satellite tool only; the other one is described in [graphics.md](graphics.md).

- **Shared:** verdicts, policy files, records and the report page, in the package `imageqa`.
- **Separate:** rules, limits and commands. Each tool has its own policy file, and neither uses the other's code.
- **Condition:** changes for one tool must not alter the other's verdicts.

## Success metrics

The MVP succeeds if it meets every target on a held-out set of 600 labelled tiles, 200 of them defective.

| Metric | Definition | Target |
| --- | --- | --- |
| Defect recall | Defective tiles given `WARN` or `FAIL` | At least 95% |
| `FAIL` precision | Failed tiles that are truly defective | At least 90% |
| `WARN` rate | Tiles sent to a person | At most 15% |
| Review time | Manual minutes per batch, before and after | At least 50% lower |
| Provenance | Outputs with a complete record | 100% |
| Reproducibility | Same verdict on a rerun with the same versions | 100% |
| Speed | 95th percentile per tile, 4 cores, excluding download | At most 60 seconds |

The tool must also clearly beat the simple alternative: filtering on the cloud percentage in the metadata.

## Risks

The worst outcome is a defective tile marked `PASS`, because nobody looks at it again.

| Risk | Response |
| --- | --- |
| Defects slip through as `PASS` | Hand-check 2% of `PASS` tiles in every batch |
| The source cloud mask is wrong | Measure R6 separately; add a cloud model only if targets are missed |
| Snow, bloom or harvest looks like a defect | Compare within the same season; R9 cannot fail a tile |
| Users bypass the gate | Show measured value, threshold and mask for each verdict |
| The product format changes | Pin supported versions; R1 fails anything else |
| Experts disagree on what is defective | Agree a labelling guide and pilot it on 50 tiles |

## Milestones

1. **Core:** F1–F8 work on sample tiles.
2. **Labels:** labelling guide agreed, 50 pilot tiles labelled, simple baseline measured.
3. **Baseline checks and review:** F9, F10 and F12, with a `WARN` rate of 15% or less on calibration tiles.
4. **Pilot:** F11 live with one customer and every success metric met.
5. **Model decision:** add a model only if it raises recall without raising the `WARN` rate.

## Open questions

- [ ] Who is the pilot customer, and which region and dates?
- [ ] Is 30 m enough for their smallest objects?
- [ ] How long does manual review of a batch take today?
- [ ] Which costs them more: a missed defect or a good tile rejected?
- [ ] Should R6 also count pixels next to cloud or shadow? The MVP does not.

R6 reads cloud from Fmask bit 1 and cloud shadow from bit 3, as documented in [NASA’s HLS v2.0 tutorial](https://github.com/nasa/HLS-Data-Resources/blob/main/python/tutorials/HLS_Tutorial.ipynb).
