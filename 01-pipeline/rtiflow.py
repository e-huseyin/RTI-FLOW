#!/usr/bin/env python3
"""RTI-Flow — Unified RTI processing pipeline"""

import os, sys, json, glob, struct, subprocess, re, hashlib, shutil, shlex
import logging, urllib.parse
from datetime import datetime

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import (Progress, BarColumn, SpinnerColumn,
                           TextColumn, TimeElapsedColumn, TaskProgressColumn)
from rich import box

console = Console()

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                          USER CONFIGURATION                                ║
# ╠══════════════════════════════════════════════════════════════════════════════╣
# ║  Edit the values in this section before first use.                         ║
# ║  Everything else in this file can be left unchanged.                       ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

# ── 1. Tool paths ──────────────────────────────────────────────────────────────
#        RELIGHT_CLI : full path to the relight-cli binary (build from source)
#        DARKTABLE   : full path to darktable-cli (default: macOS .app bundle)

RELIGHT_CLI = "/Users/huseyerd/relight/build/relight-cli/relight-cli"
DARKTABLE   = '/Applications/darktable.app/Contents/MacOS/darktable-cli'

# ── 2. RTI dome hardware ───────────────────────────────────────────────────────
#        DOME_RADIUS_MM : inner radius of the dome hemisphere (mm)
#        V_REF_MM       : calibration sphere centre height above baseboard (mm)
#        IMAGE_WIDTH_PX : sensor width in pixels (used for light-position scaling)
#        DEFAULT_LP     : default light-position file loaded in Relight Builder

DOME_RADIUS_MM = 230.0
V_REF_MM       = 30.0
IMAGE_WIDTH_PX = 6240
DEFAULT_LP     = os.path.join(SCRIPT_DIR, 'sphere.lp')

# ── end of USER CONFIGURATION ──────────────────────────────────────────────────

DATASETS_DIR = os.path.normpath(os.path.join(SCRIPT_DIR, '..', '02-datasets'))
LOGS_DIR     = os.path.normpath(os.path.join(SCRIPT_DIR, '..', '04-logs'))

REGISTRY_FILE  = os.path.join(SCRIPT_DIR, 'relight-registry.json')

# Fast Forge — linear output ICC profile (extracted from darktable's Linear Rec709 export)
LINEAR_REC709_ICC = os.path.join(SCRIPT_DIR, 'linear-rec709.icc')

OUTPUT_TYPES = {
    "1": ("ptm",      18, "PTM      — Polynomial Texture Map   (18 planes)", "relight-cli-ptm"),
    "2": ("hsh",      27, "HSH      — Hemispherical Harmonics  (27 planes)", "relight-cli-hsh"),
    "3": ("bilinear", 27, "Bilinear — Bilinear Interpolation   (27 planes)", "relight-cli-bilinear"),
}

FALLBACK_WB    = (2.467, 1.0, 1.646)
FALLBACK_FOCAL = 35.0
FALLBACK_APT   = 8.0

CROP_TABLE = {
    'X-S20': 1.534, 'X-T5': 1.534, 'X-T4': 1.534, 'X-T3': 1.534,
    'X-T30': 1.534, 'X-T30 II': 1.534, 'X-S10': 1.534, 'X-H2': 1.534,
    'X-H2S': 1.534, 'X100V': 1.534, 'X-Pro3': 1.534,
    'A7 III': 1.0, 'A7R IV': 1.0, 'A7C': 1.0,
    'A6600': 1.5, 'A6400': 1.5, 'A6100': 1.5,
    'Z6': 1.0, 'Z7': 1.0, 'Z6II': 1.0, 'Z7II': 1.0,
    'Z50': 1.5, 'Zfc': 1.5,
    'EOS R5': 1.0, 'EOS R6': 1.0, 'EOS R': 1.0,
    'EOS M50': 1.6, 'EOS M50 Mark II': 1.6,
    'OM-5': 2.0, 'E-M1 Mark III': 2.0, 'G9': 2.0, 'GH6': 2.0,
}


XMP_TEMPLATE = """\
<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="XMP Core 4.4.0-Exiv2">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:darktable="http://darktable.sf.net/"
   darktable:xmp_version="5"
   darktable:raw_params="0"
   darktable:auto_presets_applied="1"
   darktable:history_end="11"
   darktable:iop_order_version="4"
   darktable:history_basic_hash="0"
   darktable:history_current_hash="0">
   <darktable:masks_history>
    <rdf:Seq/>
   </darktable:masks_history>
   <darktable:history>
    <rdf:Seq>
     <rdf:li
      darktable:num="0"
      darktable:operation="demosaic"
      darktable:enabled="1"
      darktable:modversion="6"
      darktable:params="0000000000000000000000000204000001000000cdcc4c3e00000000bec1973e00000000080000000000000000000000"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="1"
      darktable:operation="colorin"
      darktable:enabled="1"
      darktable:modversion="7"
      darktable:params="gz48eJzjZhgFowABWAbaAaNgwAEAOQAAEA=="
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="2"
      darktable:operation="colorout"
      darktable:enabled="1"
      darktable:modversion="5"
      darktable:params="gz35eJxjZBgFo4CBAQAEEAAC"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="3"
      darktable:operation="gamma"
      darktable:enabled="1"
      darktable:modversion="1"
      darktable:params="0000000000000000"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="4"
      darktable:operation="temperature"
      darktable:enabled="1"
      darktable:modversion="4"
      darktable:params="WB_PARAMS_PLACEHOLDER"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="5"
      darktable:operation="exposure"
      darktable:enabled="1"
      darktable:modversion="7"
      darktable:params="00000000000000000000000000004842000080c00000000001000000"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="6"
      darktable:operation="sigmoid"
      darktable:enabled="1"
      darktable:modversion="3"
      darktable:params="0000c03f000000000000c8426c09793c000000000000c8420000000000000000000000000000000000000000000000000000000000000000"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="7"
      darktable:operation="lens"
      darktable:enabled="0"
      darktable:modversion="10"
      darktable:params="LENS_PARAMS_PLACEHOLDER"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="9"
      darktable:operation="flip"
      darktable:enabled="1"
      darktable:modversion="2"
      darktable:params="ffffffff"
      darktable:multi_name="_builtin_auto"
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="10"
      darktable:operation="flip"
      darktable:enabled="1"
      darktable:modversion="2"
      darktable:params="ffffffff"
      darktable:multi_name="_builtin_auto"
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="11"
      darktable:operation="rawprepare"
      darktable:enabled="1"
      darktable:modversion="2"
      darktable:params="060000000d0000005a00000009000000fe03fe03fe03fe03ff3f000000000000"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
    </rdf:Seq>
   </darktable:history>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""

XMP_TEMPLATE_LINEAR = """\
<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="XMP Core 4.4.0-Exiv2">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:darktable="http://darktable.sf.net/"
   darktable:xmp_version="5"
   darktable:raw_params="0"
   darktable:auto_presets_applied="1"
   darktable:history_end="8"
   darktable:iop_order_version="4"
   darktable:history_basic_hash="0"
   darktable:history_current_hash="0">
   <darktable:masks_history>
    <rdf:Seq/>
   </darktable:masks_history>
   <darktable:history>
    <rdf:Seq>
     <rdf:li
      darktable:num="0"
      darktable:operation="flip"
      darktable:enabled="1"
      darktable:modversion="2"
      darktable:params="ffffffff"
      darktable:multi_name="_builtin_auto"
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="1"
      darktable:operation="colorin"
      darktable:enabled="1"
      darktable:modversion="7"
      darktable:params="gz48eJzjZhgFowABWAbaAaNgwAEAOQAAEA=="
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="2"
      darktable:operation="colorout"
      darktable:enabled="1"
      darktable:modversion="5"
      darktable:params="gz35eJxjZBgFo4CBAQAEEAAC"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="3"
      darktable:operation="demosaic"
      darktable:enabled="1"
      darktable:modversion="6"
      darktable:params="0000000000000000000000000204000001000000cdcc4c3e00000000bec1973e00000000080000000000000000000000"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="4"
      darktable:operation="exposure"
      darktable:enabled="1"
      darktable:modversion="7"
      darktable:params="00000000000000000000000000004842000080c00000000001000000"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="5"
      darktable:operation="flip"
      darktable:enabled="1"
      darktable:modversion="2"
      darktable:params="ffffffff"
      darktable:multi_name="_builtin_auto"
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="6"
      darktable:operation="rawprepare"
      darktable:enabled="1"
      darktable:modversion="2"
      darktable:params="060000000d0000005a00000009000000fe03fe03fe03fe03ff3f000000000000"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
     <rdf:li
      darktable:num="7"
      darktable:operation="lens"
      darktable:enabled="0"
      darktable:modversion="10"
      darktable:params="LENS_PARAMS_PLACEHOLDER"
      darktable:multi_name=""
      darktable:multi_name_hand_edited="0"
      darktable:multi_priority="0"
      darktable:blendop_version="14"
      darktable:blendop_params="gz11eJxjYIAACQYYOOHEgAZY0QWAgBGLGANDgz0Ej1Q+dcF/IADRAGpyHQU="/>
    </rdf:Seq>
   </darktable:history>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""

LOGO = [
    r"██████╗ ████████╗██╗    ███████╗██╗      ██████╗ ██╗    ██╗",
    r"██╔══██╗╚══██╔══╝██║    ██╔════╝██║     ██╔═══██╗██║    ██║",
    r"██████╔╝   ██║   ██║    █████╗  ██║     ██║   ██║██║ █╗ ██║",
    r"██╔══██╗   ██║   ██║    ██╔══╝  ██║     ██║   ██║██║███╗██║",
    r"██║  ██║   ██║   ██║    ██║     ███████╗╚██████╔╝╚███╔███╔╝",
    r"╚═╝  ╚═╝   ╚═╝   ╚═╝    ╚═╝     ╚══════╝ ╚═════╝  ╚══╝╚══╝",
]

TAGLINE = "Automate your RTI processing workflow"
VERSION = "v1.0.0"

MENU = [
    ("Fast Forge",      "RAW → XMP → JPG"),
    ("Relight Builder", "JPG → PTM / HSH / Bilinear"),
    ("Quality Check",   "PTM quality metrics"),
    ("Logs",            "Browse pipeline logs"),
]

# ── Dataset tree constants ─────────────────────────────────────────────────────
_TREE_EXCLUDE = {
    'raw', 'jpg', 'jpg-export', '.ds_store',
}

def _tree_excluded(name):
    nl = name.lower()
    return (nl.startswith('.') or
            nl in _TREE_EXCLUDE or
            nl.startswith('jpg-export') or
            nl.startswith('relight-cli-'))

# ── Logging ────────────────────────────────────────────────────────────────────

def _make_logger(module, label=''):
    log_dir = os.path.join(LOGS_DIR, module)
    os.makedirs(log_dir, exist_ok=True)
    ts   = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    safe = re.sub(r'[^\w\-]', '_', label)[:40]
    filename = f"{ts}_{safe}.log" if safe else f"{ts}.log"
    log_path = os.path.join(log_dir, filename)

    logger = logging.getLogger(f'rtiflow.{module}.{ts}')
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    fh = logging.FileHandler(log_path, encoding='utf-8')
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter('[%(asctime)s] %(levelname)-7s %(message)s',
                                      datefmt='%H:%M:%S'))
    logger.addHandler(fh)
    logger.info(f"Log: {log_path}")
    return logger, log_path


# ── Rich UI helpers ─────────────────────────────────────────────────────────────

def _ask(prompt, default=''):
    """Single-line input. Returns None when user types Q/B or presses Ctrl-C."""
    try:
        val = input(prompt).strip()
    except (KeyboardInterrupt, EOFError):
        return None
    if val.upper() in ('Q', 'B'):
        return None
    return val if val else default


def _wait_enter(msg="  Press Enter to continue (Q go back)"):
    try:
        input(msg)
    except (KeyboardInterrupt, EOFError):
        pass

# ── Dataset tree browser ───────────────────────────────────────────────────────

def _build_dataset_tree(root, max_depth=3):
    """Return flat list of (tree_prefix, display_name, full_path) for all
    non-excluded subdirectories under root, up to max_depth levels."""
    items = []

    def walk(path, prefix, parent_prefix, depth):
        if depth > max_depth:
            return
        try:
            entries = sorted(
                [e for e in os.scandir(path)
                 if e.is_dir() and not _tree_excluded(e.name)],
                key=lambda e: e.name
            )
        except PermissionError:
            return
        for i, entry in enumerate(entries):
            is_last   = (i == len(entries) - 1)
            connector = '└─ ' if is_last else '├─ '
            ext       = '   ' if is_last else '│  '
            items.append((parent_prefix + connector, entry.name, entry.path))
            walk(entry.path, prefix + ext, parent_prefix + ext, depth + 1)

    walk(root, '', '', 1)
    return items


def _dataset_picker(title, subtitle=''):
    """Numbered dataset tree. Returns relative path or '' if cancelled."""
    console.print()
    console.rule(f"[bold cyan]{title}[/bold cyan]  [dim]{subtitle}[/dim]")
    console.print(f"  [dim]Root:[/dim] {DATASETS_DIR}")
    console.print()

    tree_items = _build_dataset_tree(DATASETS_DIR)
    if not tree_items:
        console.print("  [yellow]No datasets yet — add folders to 02-datasets/[/yellow]")
        return ''

    for i, (prefix, name, _) in enumerate(tree_items, 1):
        console.print(f"  [bold cyan]{i:>3}.[/bold cyan]  [dim]{prefix}[/dim][white]{name}[/white]")

    console.print()
    console.print("[dim]  Type a number to select, or type a path directly. Q to cancel.[/dim]")
    val = _ask("  Dataset: ")
    if val is None:
        return ''
    try:
        idx = int(val) - 1
        if 0 <= idx < len(tree_items):
            return os.path.relpath(tree_items[idx][2], DATASETS_DIR)
    except ValueError:
        pass
    return val.replace('\\ ', ' ').strip().strip("'\"")


# ── Fast Forge pipeline helpers ────────────────────────────────────────────────

def _resolve_dataset(arg):
    # strip shell-style backslash escaping (users sometimes type "Rupe\ Magna")
    arg = arg.replace('\\ ', ' ').strip().strip("'\"")
    if os.path.isabs(arg):
        return os.path.normpath(arg)
    return os.path.normpath(os.path.join(DATASETS_DIR, arg))


def _find_subdir(base, name):
    base = os.path.abspath(base)
    if os.path.basename(base) == name and os.path.isdir(base):
        return base
    direct = os.path.join(base, name)
    if os.path.isdir(direct):
        return direct
    try:
        for child in sorted(os.listdir(base)):
            candidate = os.path.join(base, child, name)
            if os.path.isdir(candidate):
                return candidate
    except PermissionError:
        pass
    return None


def _find_jpg_export_dir(base):
    """Return the best jpg-export* directory under base.
    Prefers exact 'jpg-export', then first sorted 'jpg-export-*' variant.
    Searches base itself, then one level down."""
    base = os.path.abspath(base)
    candidates = []
    for search_root in [base] + [os.path.join(base, c)
                                  for c in sorted(os.listdir(base))
                                  if os.path.isdir(os.path.join(base, c))]:
        try:
            for entry in sorted(os.listdir(search_root)):
                if entry == 'jpg-export' or entry.startswith('jpg-export-'):
                    full = os.path.join(search_root, entry)
                    if os.path.isdir(full):
                        candidates.append(full)
        except (PermissionError, NotADirectoryError):
            pass
        if candidates:
            break
    if not candidates:
        return None
    exact = [c for c in candidates if os.path.basename(c) == 'jpg-export']
    return exact[0] if exact else candidates[0]


def _find_all_raw_datasets(base):
    """Return sorted list of dataset dirs that contain a raw/ folder with RAF files.
    Stops descending into a directory once a raw/ folder is found."""
    base = os.path.abspath(base)
    found = []
    for dirpath, dirnames, _ in os.walk(base):
        dirnames.sort()
        if 'raw' in dirnames:
            raw_path = os.path.join(dirpath, 'raw')
            rafs = (glob.glob(os.path.join(raw_path, '*.RAF')) +
                    glob.glob(os.path.join(raw_path, '*.raf')))
            if rafs:
                found.append(dirpath)
            dirnames.clear()
    return found


def _read_camera_info(raf_path):
    try:
        result = subprocess.run(
            ['exiftool', '-Make', '-Model', '-LensModel', '-s3', raf_path],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            lines = [l.strip() for l in result.stdout.strip().splitlines()]
            make  = lines[0] if len(lines) > 0 else ''
            model = lines[1] if len(lines) > 1 else ''
            lens  = lines[2] if len(lines) > 2 else ''
            return make.strip(), model.strip(), lens.strip()
    except Exception:
        pass
    return '', '', ''


def _get_crop(model):
    for key, crop in CROP_TABLE.items():
        if key.lower() in model.lower() or model.lower() in key.lower():
            return crop
    return 1.0


def _read_wb(raf_path):
    try:
        import rawpy
        with rawpy.imread(raf_path) as raw:
            r, g1, b, g2 = raw.camera_whitebalance
            g = (g1 + g2) / 2.0 if g2 > 0 else g1
            return (r / g, 1.0, b / g)
    except Exception:
        return None


def _read_focal_aperture(raf_path):
    try:
        result = subprocess.run(
            ['exiftool', '-FocalLength', '-Aperture', '-s3', raf_path],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            lines = result.stdout.strip().splitlines()
            if len(lines) >= 2:
                focal = float(lines[0].split()[0])
                apt   = float(lines[1])
                if focal > 0 and apt > 0:
                    return (focal, apt)
    except Exception:
        pass
    try:
        import rawpy
        with rawpy.imread(raf_path) as raw:
            m = raw.metadata
            focal = float(m.focal_len) if m.focal_len else None
            apt   = float(m.aperture)  if m.aperture  else None
            if focal and apt:
                return (focal, apt)
    except Exception:
        pass
    return None


def _estimate_kelvin(r_g, b_g):
    rb = r_g / b_g
    cct_inv = 0.000201 * rb - 0.0000894
    if cct_inv <= 0:
        return None
    return int(round(1.0 / cct_inv, -2))


def _encode_wb(r, g, b):
    return struct.pack('<ffffi', r, g, b, 1.0, 2).hex()


def _encode_exposure(ev):
    return struct.pack('<ifffff i', 0, 0.0, float(ev), 50.0, -4.0, 0, 1).hex()


def _encode_lens(camera_model, lens_name, focal, aperture, crop):
    cam_b  = camera_model.encode()[:127].ljust(128, b'\x00')
    lens_b = lens_name.encode()[:127].ljust(128, b'\x00')
    return struct.pack(
        '<iii5fi128s128si7fifi3f2f',
        0, 7, 0,
        1.0, float(crop), float(focal), float(aperture), 1000.0,
        1,
        cam_b, lens_b,
        0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0,
        1, 1.0, 0,
        0.0, 0.5, 0.5,
        0.0, 0.0
    ).hex()


def _fix_icc(jpg_dir):
    from PIL import Image
    ICC_MARKER = b'\xff\xe2'
    ICC_HEADER = b'ICC_PROFILE\x00'
    fixed = 0
    for jpg_path in sorted(glob.glob(os.path.join(jpg_dir, '*.jpg'))):
        with open(jpg_path, 'rb') as f:
            data = bytearray(f.read())
        pos = 0
        while pos < len(data) - 4:
            if data[pos:pos+2] == ICC_MARKER:
                chunk_len = (data[pos+2] << 8) | data[pos+3]
                if data[pos+4:pos+4+len(ICC_HEADER)] == ICC_HEADER:
                    ts = pos + 4 + len(ICC_HEADER) + 2 + 24
                    for i in range(12):
                        data[ts+i] = 0
                    with open(jpg_path, 'wb') as f:
                        f.write(data)
                    fixed += 1
                    break
                pos += 2 + chunk_len
            else:
                pos += 1
    jpgs = glob.glob(os.path.join(jpg_dir, '*.jpg'))
    hashes = set(
        hashlib.md5(Image.open(p).info.get('icc_profile', b'')).hexdigest()[:8]
        for p in jpgs
    )
    status = 'OK' if len(hashes) == 1 else 'ERROR — profiles still differ!'
    print(f"      ICC fix: {fixed} file(s) patched — {status}")


def _fix_focal_plane(out_jpg, raw_dir, crop=None, logger=None):
    """Copy FocalPlane tags from the matching camera JPG to the darktable output.
    RelightLab uses these to compute the correct 35mm equivalent focal length.
    Primary source: Fujifilm firmware (camera JPG in the sibling 'jpg/' directory).
    Fallback: compute from crop factor (36mm / crop = sensor width).
    Returns True if patched, False on failure."""
    dataset_dir = os.path.dirname(raw_dir)
    jpg_dir = os.path.join(dataset_dir, 'jpg')
    base_name = os.path.splitext(os.path.basename(out_jpg))[0]
    cam_jpg = None
    for ext in ('.JPG', '.jpg', '.JPEG', '.jpeg'):
        candidate = os.path.join(jpg_dir, base_name + ext)
        if os.path.exists(candidate):
            cam_jpg = candidate
            break
    if cam_jpg:
        result = subprocess.run(
            ['exiftool', '-overwrite_original', '-q',
             '-TagsFromFile', cam_jpg,
             '-FocalPlaneXResolution', '-FocalPlaneYResolution', '-FocalPlaneResolutionUnit',
             out_jpg],
            capture_output=True, text=True
        )
        if result.returncode != 0 and logger:
            logger.warning(f"FocalPlane copy failed for {out_jpg}: {result.stderr.strip()}")
        return result.returncode == 0
    if crop is None:
        return False
    dim = subprocess.run(
        ['exiftool', '-s3', '-ImageWidth', '-ImageHeight', out_jpg],
        capture_output=True, text=True
    )
    if dim.returncode != 0:
        return False
    lines = dim.stdout.strip().splitlines()
    if len(lines) < 2:
        return False
    try:
        img_w, img_h = int(lines[0]), int(lines[1])
    except ValueError:
        return False
    fp_x = img_w / ((36.0 / crop) / 10.0)
    fp_y = img_h / ((24.0 / crop) / 10.0)
    result = subprocess.run(
        ['exiftool', '-overwrite_original', '-q',
         f'-FocalPlaneXResolution={fp_x:.4f}',
         f'-FocalPlaneYResolution={fp_y:.4f}',
         '-FocalPlaneResolutionUnit=3',
         out_jpg],
        capture_output=True, text=True
    )
    if result.returncode != 0 and logger:
        logger.warning(f"FocalPlane fallback failed for {out_jpg}: {result.stderr.strip()}")
    return result.returncode == 0


def _fix_linear_icc(jpg_dir, logger=None):
    """Replace embedded ICC profile with Linear Rec.709 in all JPGs in jpg_dir."""
    if not os.path.exists(LINEAR_REC709_ICC):
        msg = f"linear-rec709.icc not found at {LINEAR_REC709_ICC}"
        print(f"      ICC linear: {msg} — skipping")
        if logger:
            logger.warning(msg)
        return
    jpg_files = sorted(glob.glob(os.path.join(jpg_dir, '*.jpg')))
    if not jpg_files:
        return
    result = subprocess.run(
        ['exiftool', '-overwrite_original', '-q',
         f'-icc_profile<={LINEAR_REC709_ICC}'] + jpg_files,
        capture_output=True, text=True
    )
    if result.returncode == 0:
        print(f"      ICC linear: Linear Rec.709 embedded in {len(jpg_files)} file(s)")
        if logger:
            logger.info(f"Linear Rec.709 ICC embedded: {len(jpg_files)} files")
    else:
        print(f"      ICC linear: embedding failed — {result.stderr.strip()[:80]}")
        if logger:
            logger.warning(f"ICC embedding failed: {result.stderr.strip()}")


def _fast_forge_pipeline(dataset_arg, exposure_ev=0.0, linear=False, lens_correction=False, quality=95, logger=None):
    base    = _resolve_dataset(dataset_arg)
    raw_dir = _find_subdir(base, 'raw')
    if not raw_dir:
        raise RuntimeError(f"No 'raw' folder found under {base}")
    dataset_dir = os.path.dirname(raw_dir)
    linear_sfx  = '-linear' if linear else ''
    lc_sfx      = '-LC'     if lens_correction else ''
    out_dir     = os.path.join(dataset_dir, 'jpg-export' + linear_sfx + lc_sfx)

    raf_files = sorted(glob.glob(os.path.join(raw_dir, '*.RAF')) +
                       glob.glob(os.path.join(raw_dir, '*.raf')))
    if not raf_files:
        raise RuntimeError(f"No RAF files in {raw_dir}")

    lc_label   = "LC ON" if lens_correction else "LC OFF"
    mode_label = ("Linear Rec.709" if linear else "sRGB") + f"  [{lc_label}]"
    print(f"\nDataset  : {os.path.basename(dataset_dir)}")
    print(f"RAF files: {len(raf_files)}")
    print(f"Mode     : {mode_label}")
    print(f"Output   : {os.path.basename(out_dir)}\n")
    if logger:
        logger.info(f"Dataset: {dataset_dir}  |  {len(raf_files)} RAF  |  {mode_label}")

    make, model, lens_exif = _read_camera_info(raf_files[0])
    crop = _get_crop(model)

    print(f"  Camera : {(make + ' ' + model).strip() or 'not detected'}")
    print(f"  Lens   : {lens_exif or '(not detected — lens correction skipped)'}")
    print(f"  Crop   : {crop}x")

    # Use EXIF lens; if not found, skip lens correction (no interactive prompt)
    lens_name    = lens_exif or ''
    camera_model = model or ''

    print(f"\n{'='*55}")
    print(f"Dataset : {dataset_dir}")
    print(f"{'='*55}")

    # 1. White Balance
    print("\n[1/4] Reading White Balance...")
    if logger:
        logger.info("Step 1 — Reading White Balance")
    CAL_KEYWORDS = ('calibration', 'grey', 'gray', 'white')
    cal_files = [r for r in raf_files
                 if any(k in os.path.basename(r).lower() for k in CAL_KEYWORDS)]
    wb_src   = cal_files[0] if cal_files else raf_files[0]
    wb_label = f"{'calibration' if cal_files else 'first'} frame ({os.path.basename(wb_src)})"

    wb = _read_wb(wb_src)
    if wb:
        wb_r, _, wb_b = wb
        kelvin = _estimate_kelvin(wb_r, wb_b)
        k_str  = f"~{kelvin} K" if kelvin else "?"
        print(f"      Source      : {wb_label}")
        print(f"      Temperature : {k_str}")
        print(f"      Multipliers : R={wb_r:.4f}  G=1.0000  B={wb_b:.4f}")
        if logger:
            logger.info(f"WB: R={wb_r:.4f} B={wb_b:.4f}  {k_str}")
    else:
        wb_r, wb_b = FALLBACK_WB[0], FALLBACK_WB[2]
        print(f"      EXIF unavailable, using fallback: R={wb_r}  B={wb_b}")
        if logger:
            logger.warning("WB: EXIF unavailable, using fallback")

    # 2. Focal & Aperture
    print("\n[2/4] Reading lens EXIF...")
    if logger:
        logger.info("Step 2 — Reading lens EXIF")
    fa = _read_focal_aperture(raf_files[0])
    if fa:
        focal, aperture = fa
        print(f"      Focal: {focal:.1f}mm  |  Aperture: f/{aperture:.1f}")
    else:
        focal, aperture = FALLBACK_FOCAL, FALLBACK_APT
        print(f"      EXIF unavailable, using fallback: {focal}mm f/{aperture}")
    print(f"      Exposure: {exposure_ev:+.1f} EV")
    if logger:
        logger.info(f"Focal: {focal}mm  Aperture: f/{aperture}  EV: {exposure_ev:+.1f}")

    # 3. XMP
    print("\n[3/4] Creating XMP files...")
    if logger:
        logger.info("Step 3 — Creating XMP files")
    exposure_params = _encode_exposure(exposure_ev)
    lens_params     = _encode_lens(camera_model, lens_name, focal, aperture, crop)

    if linear:
        tmpl = XMP_TEMPLATE_LINEAR.replace(
            '00000000000000000000000000004842000080c00000000001000000', exposure_params)
        tmpl = tmpl.replace('LENS_PARAMS_PLACEHOLDER', lens_params)
        if lens_correction:
            tmpl = tmpl.replace(
                'darktable:operation="lens"\n      darktable:enabled="0"',
                'darktable:operation="lens"\n      darktable:enabled="1"'
            )
    else:
        wb_params = _encode_wb(wb_r, 1.0, wb_b)
        tmpl = XMP_TEMPLATE.replace('WB_PARAMS_PLACEHOLDER', wb_params)
        tmpl = tmpl.replace('00000000000000000000000000004842000080c00000000001000000', exposure_params)
        tmpl = tmpl.replace('LENS_PARAMS_PLACEHOLDER', lens_params)
        if lens_correction:
            tmpl = tmpl.replace(
                'darktable:operation="lens"\n      darktable:enabled="0"',
                'darktable:operation="lens"\n      darktable:enabled="1"'
            )

    created = 0
    for raf in raf_files:
        xmp_path = raf + '.xmp'
        with open(xmp_path, 'w') as f:
            f.write(tmpl)
        created += 1

    print(f"      {created} XMP files written")
    if logger:
        logger.info(f"XMP: {created} written")

    # 4. RAF → JPG
    print(f"\n[4/4] Converting RAF → JPG...")
    if logger:
        logger.info("Step 4 — Converting RAF → JPG")
    os.makedirs(out_dir, exist_ok=True)
    ok = fail = 0
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Converting", total=len(raf_files))
        for raf in raf_files:
            base_name = os.path.splitext(os.path.basename(raf))[0]
            out = os.path.join(out_dir, base_name + '.jpg')
            progress.update(task, description=f"[dim]{base_name}[/dim]")
            subprocess.run(
                [DARKTABLE, raf, raf + '.xmp', out,
                 '--icc-type', 'LIN_REC709' if linear else 'SRGB',
                 '--core', '--library', ':memory:',
                 '--conf', f'plugins/imageio/format/jpeg/quality={quality}',
                 '--conf', 'plugins/imageio/format/jpeg/subsample=1'],
                capture_output=True
            )
            if os.path.exists(out):
                ok += 1
                _fix_focal_plane(out, raw_dir, crop=crop, logger=logger)
                logger.debug(f"OK: {base_name}")
            else:
                fail += 1
                logger.warning(f"FAIL: {base_name}")
            progress.advance(task)

    print(f"\n      Export: {ok} OK, {fail} FAIL")

    if linear:
        _fix_linear_icc(out_dir, logger=logger)
    else:
        _fix_icc(out_dir)
    if logger:
        logger.info(f"Export complete: {ok} OK, {fail} FAIL → {out_dir}")

    print(f"\n{'='*55}")
    print(f"Done → {out_dir}")
    print(f"{'='*55}\n")


# ── Fast Forge screen ──────────────────────────────────────────────────────────

def run_fast_forge():
    console.clear()
    dataset = _dataset_picker("FAST FORGE",
                              "·  RAW → XMP → JPG  ·  full pipeline automation")
    if not dataset:
        return

    console.print()
    console.print("  [bold cyan]1.[/bold cyan]  sRGB            — sigmoid + gamma   (visual documentation)")
    console.print("  [bold cyan]2.[/bold cyan]  Linear Rec.709  — raw, scientific output  (sphere calibration / RTI)")
    console.print()
    mode_in = _ask("  Colour mode [1/2, Q back]: ", default="1")
    if mode_in is None:
        return
    if mode_in not in ("1", "2"):
        mode_in = "1"
    linear     = (mode_in == "2")
    mode_label = "Linear Rec.709" if linear else "sRGB"

    console.print()
    console.print("  [bold cyan]1.[/bold cyan]  Lens correction OFF  — recommended for sphere calibration")
    console.print("  [bold cyan]2.[/bold cyan]  Lens correction ON   — distortion correction active")
    console.print()
    lc_in = _ask("  Lens correction [1/2, Q back]: ", default="1")
    if lc_in is None:
        return
    lens_correction = (lc_in == "2")
    lc_label = "LC ON" if lens_correction else "LC OFF"

    console.print()
    q_in = _ask("  JPEG quality [1-100, Enter=95]: ", default="95")
    if q_in is None:
        return
    try:
        quality = max(1, min(100, int(q_in)))
    except ValueError:
        quality = 95

    ev_in = _ask("  Exposure EV [Enter=0]: ", default="0")
    if ev_in is None:
        return
    try:
        ev = float(ev_in.replace(',', '.'))
    except ValueError:
        ev = 0.0

    logger, log_path = _make_logger('fast-forge', dataset.replace('/', '-'))

    console.print()
    info = Table(show_header=False, box=box.SIMPLE, padding=(0, 1))
    info.add_column("Key",   style="dim",   no_wrap=True)
    info.add_column("Value", style="white")
    info.add_row("Dataset",  dataset)
    info.add_row("Mode",     mode_label)
    info.add_row("Lens",     lc_label)
    info.add_row("Quality",  f"{quality}%")
    info.add_row("Exposure", f"EV{ev:+.1f}")
    info.add_row("Log",      os.path.basename(log_path))
    console.print(Panel(info, title="[bold cyan]FAST FORGE[/bold cyan]", expand=False))
    console.print()

    base = _resolve_dataset(dataset)
    datasets_list = _find_all_raw_datasets(base)
    if not datasets_list:
        console.print(f"  [red][!] No datasets with RAF files found under: {base}[/red]")
        _wait_enter()
        return

    total = len(datasets_list)
    for i, ds_path in enumerate(datasets_list, 1):
        if total > 1:
            console.rule(f"[dim][{i}/{total}]  {os.path.basename(ds_path)}[/dim]")
        try:
            _fast_forge_pipeline(ds_path, exposure_ev=ev, linear=linear,
                                 lens_correction=lens_correction,
                                 quality=quality, logger=logger)
        except Exception as e:
            console.print(f"  [red][!] Error in {os.path.basename(ds_path)}: {e}[/red]")
            logger.error(f"{os.path.basename(ds_path)}: {e}")

    if total > 1:
        console.rule("[dim]All datasets complete[/dim]")
    _wait_enter()


# ── Relight Builder ────────────────────────────────────────────────────────────

def run_relight_builder():
    console.clear()
    dataset_raw = _dataset_picker("RELIGHT BUILDER",
                                  "·  JPG → PTM / HSH / Bilinear  ·  relight-cli wrapper")
    if not dataset_raw:
        return

    dataset_raw = dataset_raw.replace('\\ ', ' ')
    base_input  = _resolve_dataset(dataset_raw)
    dataset_dir = _find_jpg_export_dir(base_input) or base_input

    console.print()
    console.print(Panel(f"[dim]Dataset:[/dim] {dataset_dir}",
                        title="[bold cyan]RELIGHT BUILDER[/bold cyan]", expand=False))
    console.print()
    console.print("  [bold cyan]1.[/bold cyan]  PTM      — Polynomial Texture Map   (18 planes)")
    console.print("  [bold cyan]2.[/bold cyan]  HSH      — Hemispherical Harmonics  (27 planes)")
    console.print("  [bold cyan]3.[/bold cyan]  Bilinear — Bilinear Interpolation   (27 planes)")
    console.print()

    otype = _ask("  Output type [1/2/3, Enter=1]: ", default="1")
    if otype is None:
        return
    if otype not in OUTPUT_TYPES:
        otype = "1"

    lp_raw = _ask("  sphere.lp path [Enter=auto]: ", default="")
    if lp_raw is None:
        return

    iw_raw = _ask("  Image width mm [Enter=354.33]: ", default="")
    if iw_raw is None:
        return

    oh_raw = _ask(f"  Object height mm [Enter={V_REF_MM:.0f}]: ", default="")
    if oh_raw is None:
        return

    try:
        image_width_mm   = float(iw_raw.replace(",", ".")) if iw_raw else 354.33
    except ValueError:
        image_width_mm   = 354.33
    try:
        object_height_mm = float(oh_raw.replace(",", ".")) if oh_raw else V_REF_MM
    except ValueError:
        object_height_mm = V_REF_MM

    basis, nplanes, desc, folder_suffix = OUTPUT_TYPES[otype]
    planes_flag = ["-p", str(nplanes)] if nplanes > 0 else []

    output_dir = os.path.join(os.path.dirname(dataset_dir), folder_suffix)
    if os.path.exists(output_dir):
        base_out = output_dir
        n = 2
        while os.path.exists(output_dir):
            output_dir = f"{base_out}-{n}"; n += 1

    if lp_raw.strip():
        lp_file = os.path.abspath(os.path.expanduser(lp_raw.strip()))
    else:
        auto_lp = next(
            (os.path.join(dataset_dir, f)
             for f in (os.listdir(dataset_dir) if os.path.isdir(dataset_dir) else [])
             if f.endswith(".lp")),
            None
        )
        lp_file = auto_lp if auto_lp else DEFAULT_LP

    r_ratio   = DOME_RADIUS_MM / image_width_mm
    v_corr_mm = V_REF_MM - object_height_mm
    v_corr    = v_corr_mm / image_width_mm
    px_size   = image_width_mm / IMAGE_WIDTH_PX

    cmd_parts = [
        RELIGHT_CLI,
        "-b", basis,
        *planes_flag,
        "-n", "-m", "-v",
        "-q", "100",
        "-3", f"{r_ratio:.6f}:{v_corr:.6f}",
        "-P", f"{px_size:.8f}",
        dataset_dir,
        output_dir,
    ]
    full_cmd = f"(ulimit -n 1024; {' '.join(shlex.quote(p) for p in cmd_parts)})"

    errors = []
    if not os.path.isdir(dataset_dir):
        errors.append(f"Dataset not found: {dataset_dir}")
    if not os.path.exists(lp_file):
        errors.append(f"sphere.lp not found: {lp_file}")
    if not os.path.exists(RELIGHT_CLI):
        errors.append(f"relight-cli not found: {RELIGHT_CLI}")

    if errors:
        for e in errors:
            console.print(f"  [red][!] {e}[/red]")
        _wait_enter()
        return

    logger, log_path = _make_logger('relight', os.path.basename(dataset_dir))
    logger.info(f"Dataset: {dataset_dir}")
    logger.info(f"Output:  {output_dir}")
    logger.info(f"Type:    {desc}")
    logger.info(f"cmd:     {full_cmd}")

    info = Table(show_header=False, box=box.SIMPLE, padding=(0, 1))
    info.add_column("Key",   style="dim",   no_wrap=True)
    info.add_column("Value", style="white")
    info.add_row("Input",  dataset_dir)
    info.add_row("Output", output_dir)
    info.add_row("LP",     f"{os.path.basename(lp_file)}   -3 {r_ratio:.6f}:{v_corr:.6f}   -P {px_size:.8f}")
    info.add_row("Log",    os.path.basename(log_path))
    console.print(Panel(info,
        title=f"[bold cyan]RELIGHT BUILDER[/bold cyan]  [dim]·  {desc}[/dim]",
        expand=False))
    console.print()

    try:
        lp_dest   = os.path.join(dataset_dir, os.path.basename(lp_file))
        copied_lp = None
        if not os.path.exists(lp_dest):
            try:
                shutil.copy(lp_file, lp_dest)
                console.print(f"  Copied: {os.path.basename(lp_file)} → {os.path.basename(dataset_dir)}")
                copied_lp = lp_dest
            except Exception as e:
                console.print(f"  [yellow][!] Could not copy sphere.lp: {e}[/yellow]")

        os.makedirs(output_dir, exist_ok=True)

        sep = "─" * 60
        console.print(f"[dim]{sep}[/dim]")
        console.print(f"[dim]  {full_cmd}[/dim]")
        console.print(f"[dim]{sep}[/dim]")

        env  = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
        with Progress(SpinnerColumn(),
                      TextColumn("[progress.description]{task.description}"),
                      TimeElapsedColumn(), console=console) as progress:
            task = progress.add_task("Running relight-cli…", total=None)
            proc = subprocess.Popen(["bash", "-c", full_cmd],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, env=env, bufsize=1)
            for line in proc.stdout:
                line = line.rstrip()
                logger.debug(line)
                progress.update(task, description=f"[dim]{line[:70]}[/dim]")
            proc.wait()

        console.print(f"[dim]{sep}[/dim]")

        if copied_lp and os.path.exists(copied_lp):
            os.remove(copied_lp)

        if proc.returncode != 0:
            console.print(f"  [red][!] relight-cli exited with code {proc.returncode}[/red]")
            logger.error(f"relight-cli exit code {proc.returncode}")
        else:
            info_path = os.path.join(output_dir, "info.json")
            if os.path.exists(info_path):
                with open(info_path) as f_info:
                    info_json = json.load(f_info)
                old_px = info_json.get("pixelSizeInMM", 0)
                info_json["pixelSizeInMM"] = round(px_size, 10)
                with open(info_path, "w") as f_info:
                    json.dump(info_json, f_info, indent=2)
                console.print(f"  [green][✓][/green] pixelSizeInMM: {old_px:.10f} → {px_size:.10f}")
                logger.info(f"pixelSizeInMM: {old_px:.10f} → {px_size:.10f}")
            _registry_add(output_dir, basis)
            logger.info(f"Done → {output_dir}")
            console.print(f"  [green][✓] Done![/green]  Output: {output_dir}")

    except Exception as e:
        console.print(f"  [red][!] Error: {e}[/red]")
        logger.error(str(e))

    _wait_enter()


# ── Quality Check ──────────────────────────────────────────────────────────────

def _registry_load():
    if not os.path.exists(REGISTRY_FILE):
        return []
    try:
        with open(REGISTRY_FILE) as f:
            return json.load(f)
    except Exception:
        return []


def _registry_add(output_dir, basis):
    entries = _registry_load()
    if not any(e['path'] == output_dir for e in entries):
        entries.append({'path': output_dir, 'type': basis})
        with open(REGISTRY_FILE, 'w') as f:
            json.dump(entries, f, indent=2)


def _find_ptm_datasets():
    results = []
    for entry in _registry_load():
        path = entry.get('path', '')
        info_path = os.path.join(path, 'info.json')
        if os.path.exists(info_path):
            try:
                with open(info_path) as f:
                    info = json.load(f)
                parent = os.path.basename(os.path.dirname(path))
                name   = f"{parent} / {os.path.basename(path)}"
                results.append((name, info))
            except Exception:
                pass
    return results


def run_quality_check():
    console.clear()
    datasets = _find_ptm_datasets()

    console.print()
    console.rule("[bold cyan]QUALITY CHECK[/bold cyan]  [dim]·  PTM output analysis[/dim]")

    if not datasets:
        console.print("[yellow]  No PTM datasets found in registry.[/yellow]")
        console.print("[dim]  Run Relight Builder first to populate the registry.[/dim]")
        _wait_enter()
        return

    while True:
        t = Table(box=box.SIMPLE_HEAD, show_header=True, padding=(0, 1))
        t.add_column("#",        style="bold cyan",  width=4,  no_wrap=True)
        t.add_column("Dataset",  style="white",      min_width=36)
        t.add_column("Profile",  style="white",      no_wrap=True)
        t.add_column("Lights",   style="white",      justify="right")
        t.add_column("Scale",    style="white",      justify="right")
        t.add_column("|Bias|",   style="white",      justify="right")
        t.add_column("Status",   style="white",      no_wrap=True)

        rows_meta = []
        for idx, (name, info) in enumerate(datasets, 1):
            mats      = info.get('materials', [{}])[0]
            scale     = mats.get('scale', [])
            bias      = mats.get('bias', [])
            n_lights  = len(info.get('lights', [])) // 3
            s_avg     = sum(scale) / len(scale) if scale else 0.0
            b_avg     = sum(abs(b) for b in bias) / len(bias) if bias else 0.0
            is_linear = info.get('colorprofile', 'sRGB') == 'RGB'

            if is_linear:
                good = 0.05 <= s_avg <= 0.35
                warn = not good and 0.03 <= s_avg <= 0.45
            else:
                good = 0.30 <= s_avg <= 0.70
                warn = not good and 0.20 <= s_avg <= 0.80

            if good:
                status_str = "[green]GOOD[/green]"
                scale_str  = f"[green]{s_avg:.4f}[/green]"
            elif warn:
                status_str = "[yellow]WARN[/yellow]"
                scale_str  = f"[yellow]{s_avg:.4f}[/yellow]"
            else:
                status_str = "[red]POOR[/red]"
                scale_str  = f"[red]{s_avg:.4f}[/red]"

            profile_str = "[cyan]Linear[/cyan]" if is_linear else "sRGB"
            t.add_row(str(idx), name, profile_str, str(n_lights), scale_str, f"{b_avg:.4f}", status_str)
            rows_meta.append((name, info, s_avg, b_avg, n_lights))

        console.print(t)
        console.print("[dim]  Scale ideal range: sRGB [0.30–0.70]  ·  Linear [0.05–0.35][/dim]")
        console.print()

        choice = _ask("  Select # for details (Q/B go back): ")
        if choice is None:
            return
        try:
            idx = int(choice) - 1
            if not (0 <= idx < len(rows_meta)):
                console.print(f"  [red]Out of range (1–{len(rows_meta)})[/red]")
                continue
        except ValueError:
            console.print("  [red]Enter a number[/red]")
            continue

        name, info, s_avg, b_avg, n_lights = rows_meta[idx]
        mats      = info.get('materials', [{}])[0]
        nplanes   = info.get('nplanes', 0)
        pxmm      = info.get('pixelSizeInMM', 0)
        scale     = mats.get('scale', [])
        bias      = mats.get('bias', [])
        is_linear = info.get('colorprofile', 'sRGB') == 'RGB'
        profile   = 'Linear (RGB)' if is_linear else 'sRGB'
        ideal_str = '0.05–0.35' if is_linear else '0.30–0.70'

        d = Table(show_header=False, box=box.SIMPLE, padding=(0, 1))
        d.add_column("Key",   style="dim",   no_wrap=True)
        d.add_column("Value", style="white")
        d.add_row("Dataset",   name)
        d.add_row("Profile",   profile)
        d.add_row("Lights",    str(n_lights))
        d.add_row("Scale",     f"{s_avg:.4f}  [dim](ideal {ideal_str})[/dim]")
        d.add_row("|Bias|",    f"{b_avg:.4f}")
        d.add_row("Planes",    str(nplanes))
        d.add_row("px/mm",     f"{pxmm:.8f}")
        d.add_row("Scale raw", "  ".join(f"{v:.3f}" for v in scale[:6]) +
                  ("…" if len(scale) > 6 else ""))
        d.add_row("Bias raw",  "  ".join(f"{v:.3f}" for v in bias[:6]) +
                  ("…" if len(bias) > 6 else ""))

        if is_linear:
            if s_avg < 0.03 or s_avg > 0.45:
                note = "[red]Scale far from expected range (linear input) — check exposure / LP file[/red]"
            elif s_avg < 0.05 or s_avg > 0.35:
                note = "[yellow]Scale slightly outside ideal range for linear input[/yellow]"
            else:
                note = "[green]Scale within ideal range for linear input[/green]"
        else:
            if s_avg < 0.20 or s_avg > 0.80:
                note = "[red]Scale far from expected range — check exposure / LP file[/red]"
            elif s_avg < 0.30 or s_avg > 0.70:
                note = "[yellow]Scale slightly outside ideal range[/yellow]"
            else:
                note = "[green]Scale within ideal range[/green]"

        console.print(Panel(d, title=f"[bold]{name}[/bold]", expand=False))
        console.print(f"  {note}")
        console.print()
        _wait_enter()


# ── Logs ───────────────────────────────────────────────────────────────────────

_LOG_MODULES = ['fast-forge', 'relight']


def _collect_logs():
    """Return list of (label, full_path) sorted newest-first per module."""
    entries = []
    for mod in _LOG_MODULES:
        mod_dir = os.path.join(LOGS_DIR, mod)
        if not os.path.isdir(mod_dir):
            continue
        files = sorted(
            glob.glob(os.path.join(mod_dir, '*.log')),
            key=os.path.getmtime, reverse=True
        )
        for f in files:
            size  = os.path.getsize(f)
            s_str = f"{size // 1024}KB" if size >= 1024 else f"{size}B"
            name  = os.path.basename(f)
            label = f"[{mod:<16}]  {name}  ({s_str})"
            entries.append((label, f))
    return entries


def _view_log_file(log_path):
    try:
        with open(log_path, encoding='utf-8', errors='replace') as f:
            content = f.read()
    except Exception as e:
        console.print(f"[red]Error reading log: {e}[/red]")
        _wait_enter()
        return

    name = os.path.basename(log_path)
    with console.pager(styles=True):
        console.rule(f"[bold cyan]LOGS[/bold cyan]  [dim]·  {name}[/dim]")
        console.print(f"[dim]{log_path}[/dim]")
        console.print()
        for line in content.splitlines():
            if ' ERROR ' in line or ' [!]' in line:
                console.print(f"[red]{line}[/red]")
            elif ' WARNING' in line:
                console.print(f"[yellow]{line}[/yellow]")
            elif ' INFO   ' in line or '[✓]' in line:
                console.print(f"[green]{line}[/green]")
            else:
                console.print(line)


def run_log_viewer():
    while True:
        console.clear()
        logs = _collect_logs()
        console.print()
        console.rule("[bold cyan]LOGS[/bold cyan]  [dim]·  Pipeline logs[/dim]")

        if not logs:
            console.print("[yellow]  No log files found yet.[/yellow]")
            console.print(f"[dim]  Logs are written to: {LOGS_DIR}[/dim]")
            _wait_enter()
            return

        t = Table(box=box.SIMPLE_HEAD, show_header=True, padding=(0, 1))
        t.add_column("#",        style="bold cyan", width=4,  no_wrap=True)
        t.add_column("Module",   style="dim",       no_wrap=True)
        t.add_column("Filename", style="white")
        t.add_column("Size",     style="dim",       justify="right")

        for i, (label, fpath) in enumerate(logs, 1):
            parts     = label.split('  ')
            mod_part  = parts[0].strip('[]') if parts else ''
            name_part = parts[1].strip()     if len(parts) > 1 else ''
            size_part = parts[2].strip('()') if len(parts) > 2 else ''
            t.add_row(str(i), mod_part, name_part, size_part)

        console.print(t)

        choice = _ask("  Log # to view (Q/B back): ")
        if choice is None:
            return
        try:
            idx = int(choice) - 1
            if 0 <= idx < len(logs):
                _view_log_file(logs[idx][1])
            else:
                console.print(f"  [red]Out of range (1–{len(logs)})[/red]")
        except ValueError:
            console.print("  [red]Enter a number[/red]")


def draw_home():
    console.clear()
    console.print()
    for line in LOGO:
        console.print(f"[bold cyan]{line}[/bold cyan]")
    console.print()
    console.print(f"[dim]{TAGLINE}  ·  {VERSION}[/dim]")
    console.print()
    console.rule(style="dim")
    console.print()

    t = Table(show_header=False, box=box.SIMPLE, padding=(0, 1), show_edge=False)
    t.add_column("Num",  style="bold cyan",  no_wrap=True, width=4)
    t.add_column("Name", style="bold white", no_wrap=True, width=22)
    t.add_column("Desc", style="dim")
    for i, (name, desc) in enumerate(MENU, 1):
        t.add_row(f"{i}.", name, desc)
    t.add_row("Q.", "Quit", "")
    console.print(t)
    console.print()


def main():
    DISPATCH = {
        '1': run_fast_forge,
        '2': run_relight_builder,
        '3': run_quality_check,
        '4': run_log_viewer,
    }

    while True:
        draw_home()
        choice = _ask("  Select: ")
        if choice is None or choice.upper() == 'Q':
            break
        fn = DISPATCH.get(choice)
        if fn:
            try:
                fn()
            except KeyboardInterrupt:
                console.print()
        else:
            console.print(f"  [red]Invalid choice: {choice!r}[/red]")


if __name__ == '__main__':
    for d in [DATASETS_DIR,
              os.path.join(LOGS_DIR, 'fast-forge'),
              os.path.join(LOGS_DIR, 'relight')]:
        os.makedirs(d, exist_ok=True)

    _example = os.path.join(DATASETS_DIR, 'Site Name', 'Object-01', 'RTI-01')
    for sub in ('raw', 'jpg', 'jpg-export'):
        os.makedirs(os.path.join(_example, sub), exist_ok=True)

    try:
        main()
    except KeyboardInterrupt:
        pass
