
# RTI-FLOW — Automated RTI Processing Pipeline

![RTI-FLOW terminal interface](01-pipeline/RTIFLOW-interface.png)

## Overview

RTI-FLOW is a terminal-based pipeline that automates Reflectance Transformation Imaging (RTI) workflows from camera RAW files to finished RTI models. It was developed for the documentation of the Rupe Magna rock art site (Grosio, Lombardy, Italy) and is built around a Rich-powered terminal interface — no graphical desktop environment required.

The pipeline covers three core stages: RAW image processing via `darktable-cli` (Fast Forge), RTI model generation via `relight-cli` (Relight Builder), and PTM quality analysis (Quality Check). A companion tool, [semRTI](https://github.com/e-huseyin/semRTI), handles the semantic layer — producing FAIR-compliant RDF/Turtle Knowledge Graphs from the pipeline outputs.

The RTI models produced by this pipeline are served through **[rupemagnaviewer](https://github.com/e-huseyin/rupemagnaviewer)**, a web-based viewer for interactive RTI exploration.

> **Platform:** Developed and tested on macOS. Linux should work with minor path adjustments. Windows is not yet supported.

> **Prototype notice.** This pipeline is purpose-built for a specific hardware configuration: a Fujifilm X-S20, a custom 460 mm aluminium RTI dome (48 LEDs, 6 elevation rings), and the Rupe Magna archaeological context. It is shared as a research prototype accompanying the author's doctoral work. Adapting it to other setups requires editing the `USER CONFIGURATION` block at the top of `rtiflow.py`.

---

## Requirements

| Tool | Version | Install |
|---|---|---|
| Python | 3.10+ | `brew install python3` |
| Rich | 13.x+ | `pip3 install rich` |
| darktable-cli | 5.x | `brew install darktable` |
| ExifTool | any | `brew install exiftool` |
| relight-cli | 2026.x | build from source — see below |

### relight-cli

`relight-cli` must be built from source. Clone the [Relight repository](https://github.com/cnr-isti-vclab/relight) and follow the build instructions. After building, update the `RELIGHT_CLI` constant at the top of `rtiflow.py` with the path to the compiled binary.

> **Note:** `RELIGHT_CLI` must be updated after every new Relight build.

---

## Quick Start

```bash
python3 01-pipeline/rtiflow.py
```

Press `1`–`4` to select a module, `Enter` to confirm, `Q` to quit.

---

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/e-huseyin/rti-flow.git
cd rti-flow

# 2. Install Python dependency
pip3 install rich

# 3. Edit the USER CONFIGURATION block in 01-pipeline/rtiflow.py
#    — set RELIGHT_CLI and DARKTABLE tool paths
#    — verify DOME_RADIUS_MM, V_REF_MM, IMAGE_WIDTH_PX for your hardware
```

On first launch, the following structure is created automatically:

```
RTI-FLOW/
├── 01-pipeline/          ← scripts and calibration files (cloned)
├── 02-datasets/          ← created on first run
│   └── Site Name/
│       └── Object-01/
│           └── RTI-01/
│               ├── raw/          ← original camera RAW files
│               ├── jpg/          ← original camera JPEG files
│               └── jpg-export/   ← Fast Forge output
└── 04-logs/
    ├── fast-forge/       ← created on first run
    └── relight/          ← created on first run
```

---

## Configuration

All user-facing constants are grouped under the `USER CONFIGURATION` block at the top of `rtiflow.py`.

### Tool paths

| Constant | Default | Description |
|---|---|---|
| `RELIGHT_CLI` | `/Users/…/relight-cli` | Path to the `relight-cli` binary |
| `DARKTABLE` | `/Applications/darktable.app/…` | Path to `darktable-cli` |

### RTI dome hardware

| Constant | Default | Description |
|---|---|---|
| `DOME_RADIUS_MM` | `230.0` | Inner radius of the dome hemisphere (mm) |
| `V_REF_MM` | `30.0` | Calibration sphere centre height above baseboard (mm) |
| `IMAGE_WIDTH_PX` | `6240` | Sensor width in pixels |
| `DEFAULT_LP` | `sphere.lp` | Fallback light-position file |

---

## Project Structure

```
01-pipeline/
├── rtiflow.py          ← main application (Rich terminal interface)
├── sphere.lp           ← calibrated light-position file
└── linear-rec709.icc   ← Linear Rec.709 ICC profile for Fast Forge
```

---

## Module Reference

### Fast Forge — RAW to JPEG

Fast Forge converts a batch of RAW files to JPEG using `darktable-cli` with a fully automated four-step processing pipeline.

**Step 1 — White balance reading**

RAW white balance multipliers are read directly from EXIF. A single R/G/B set is applied uniformly across the entire dataset — per-frame WB variation would introduce false colour shifts between lighting positions, corrupting the RTI fit.

**Step 2 — Lens EXIF reading**

Camera model, lens name, crop factor, focal length, and aperture are read from the first RAW file. Crop factors are resolved from an internal lookup table covering Fujifilm X-series, Sony, Nikon Z, Canon EOS R/M, and Micro Four Thirds bodies.

**Step 3 — XMP sidecar generation**

A darktable XMP sidecar is written for each RAW file, encoding the full processing pipeline: demosaic, colour-in, colour-out, white balance, exposure, sigmoid (sRGB only), and optional lens correction.

**Step 4 — JPEG export and post-processing**

`darktable-cli` is invoked per RAW file. Two post-processing fixes are applied:

- **`_fix_focal_plane()`** — darktable does not correctly propagate `FocalLengthIn35mmFormat` from Fujifilm RAF files. The fix reads `FocalPlaneXResolution`, `FocalPlaneYResolution`, and `FocalPlaneResolutionUnit` from the corresponding in-camera JPEG (`jpg/` folder) and writes them into the exported JPEG via `exiftool`. RelightLab then computes the correct 35 mm equivalent. Skipped silently if no `jpg/` folder is present.
- **`_fix_icc()` / `_fix_linear_icc()`** — normalises the ICC profile across the batch to a single known-good value.

#### Output directory naming

| Mode | Lens correction | Output directory |
|---|---|---|
| sRGB | off | `jpg-export/` |
| sRGB | on | `jpg-export-LC/` |
| Linear Rec.709 | off | `jpg-export-linear/` |
| Linear Rec.709 | on | `jpg-export-linear-LC/` |

---

### Relight Builder — RTI Model Generation

Relight Builder wraps `relight-cli` to generate RTI models from a JPEG image set and a light-position (LP) file.

#### Light-position file resolution

The LP file is resolved in the following priority order:

1. User-specified path
2. Any `.lp` file found inside the selected dataset directory
3. `DEFAULT_LP` (`sphere.lp` at pipeline root — the calibrated reference)

#### Geometry parameters

Three parameters encode the dome geometry relative to the object:

| Parameter | Formula | Description |
|---|---|---|
| `r_ratio` | `DOME_RADIUS_MM / image_width_mm` | Dome radius normalised to image width |
| `v_corr` | `(V_REF_MM − object_height_mm) / image_width_mm` | Vertical offset correction |
| `px_size` | `image_width_mm / IMAGE_WIDTH_PX` | Physical pixel size (mm) |

#### Output types

| Code | Format | Planes | Description |
|---|---|---|---|
| 1 | PTM | 18 | Polynomial Texture Map — compact, widely supported |
| 2 | HSH | 27 | Hemispherical Harmonics — higher-order, smoother normals |
| 3 | Bilinear | 27 | Bilinear interpolation — no fitting, maximum fidelity |

Output directories follow the naming convention `relight-cli-ptm/`, `relight-cli-hsh/`, `relight-cli-bilinear/` alongside the source `jpg-export/` directory. Every completed job is appended to `relight-registry.json`.

---

### Quality Check — PTM Coefficient Analysis

Quality Check reads the completed entries in `relight-registry.json` and presents a table of PTM coefficient statistics for each processed dataset.

| Metric | Description |
|---|---|
| Lights | Number of light positions used in the fit |
| Scale (avg) | Mean of the PTM scale coefficients across all planes |
| \|Bias\| (avg) | Mean absolute value of bias coefficients |
| Status | GOOD / WARN / POOR |

| Status | Scale range | Interpretation |
|---|---|---|
| GOOD | 0.30 – 0.70 | Coefficients within expected range |
| WARN | 0.20 – 0.80 | Slightly outside ideal — check exposure or LP file |
| POOR | < 0.20 or > 0.80 | Significant deviation — likely exposure or geometry issue |

The scale coefficient is the primary quality indicator: values far from 0.5 suggest under- or over-exposed input, or a mismatch between the LP file geometry and the actual dome configuration.

---

### Log Viewer

Presents timestamped log files from Fast Forge and Relight Builder, sorted newest-first. Press `B` or `Q` to return to the main menu.

---

## Hardware Configuration

| Parameter | Value | Constant |
|---|---|---|
| Camera | Fujifilm X-S20 | — |
| Sensor width | 6240 px | `IMAGE_WIDTH_PX` |
| APS-C crop factor | 1.534 | `CROP_TABLE` |
| Dome inner radius | 230 mm | `DOME_RADIUS_MM` |
| Dome focal point (vertical offset) | 30 mm | `V_REF_MM` |
| Calibration sphere diameter | 40 mm | — |
| Calibration sphere centre height | 30 mm (= `V_REF_MM`) | — |
| LED count | 48 (6 rings × 8) | — |

The vertical offset (`V_REF_MM = 30.0`) corresponds to the calibration sphere centre height above the dome baseboard. When correctly positioned, the sphere centre coincides with the dome's focal point, ensuring LP vectors are geometrically consistent with `relight-cli`'s assumptions.

---

## Data Flow

```
02-datasets/Site Name/Object-01/RTI-01/
│
├── raw/                     ← .RAF files
│   └── *.RAF.xmp            ← XMP sidecars (generated by Fast Forge)
│
├── jpg/                     ← in-camera JPEGs (FocalPlane tag source only)
│
└── jpg-export-linear/       ← Fast Forge output (Linear Rec.709)
    └── *.jpg
        │
        └── relight-cli-ptm/ ← Relight Builder output
            ├── rti.ptm
            └── info.json
```

---

## Companion Tool

**[semRTI](https://github.com/e-huseyin/semRTI)** is the semantic layer companion to RTI-FLOW. It takes the JPEG exports and RTI outputs produced by this pipeline and generates a FAIR-compliant RDF/Turtle Knowledge Graph aligned to the Cultural Heritage Survey ODP (CHS-ODP), ArCo, DCAT 3, and W3C PROV-O.

---

**Author:** Hüseyin Erdoğan · [ORCID 0000-0002-2965-0918](https://orcid.org/0000-0002-2965-0918)  
**Affiliation:** Alma Mater Studiorum – Università di Bologna  
**License:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)  
**Version:** 2.0.0 · 2026
