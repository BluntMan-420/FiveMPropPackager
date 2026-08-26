"""
FiveM Prop Packager
--------------------
Walks a custom prop from a .odr export through to a ready-to-drop FiveM
resource (stream/*.ydr, stream/*.ytyp, fxmanifest.lua) -- or stops
partway through, depending on the mode you pick:

  * Build Resource   - full pipeline, builds the resource folder
                        (stream/*.ydr, stream/*.ytyp, fxmanifest.lua)
                        wherever you point it.
  * Just the .ydr    - OpenIV convert/watch only, then save the .ydr
                        wherever you want. No .ytyp, no resource folder.
  * Just the .ytyp   - skip OpenIV entirely, fill in archetype details,
                        and generate a standalone .ytyp file.

OpenIV has no public scripting/CLI API, so the .odr -> .ydr conversion
cannot be driven blindly from outside the app. This tool instead:

  1. Launches OpenIV for you and copies the .odr path to your clipboard.
  2. Watches a folder you choose and detects the instant your exported
     .ydr appears in it (this part is fully automatic and reliable).
  3. Generates the .ytyp / resource / fxmanifest.lua as picked above.

You still perform the actual Import / Export clicks inside OpenIV
(right-click a folder in Edit Mode -> Import -> pick the .odr; then
right-click the resulting entry -> Export -> pick the watched folder).
That is the one step no external tool can safely script, since OpenIV
exposes no automation API and its menu layout/positions vary by version.

Files, .odr / .ydr / .ytyp, can also just be dragged onto the window (or
onto the exe's icon in Explorer) instead of browsed for by hand.
"""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

import ttkbootstrap as tb
from ttkbootstrap.dialogs import Messagebox

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    _DND_AVAILABLE = True
except Exception:
    TkinterDnD = None
    DND_FILES = None
    _DND_AVAILABLE = False

_BaseTk = TkinterDnD.Tk if _DND_AVAILABLE else tk.Tk

APP_NAME = "FiveM Prop Packager"
THEME = "darkly"

CONFIG_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "FivemPropPackager"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_OPENIV_LOCATIONS = [
    r"C:\Program Files (x86)\OpenIV\OpenIV.exe",
    r"C:\Program Files\OpenIV\OpenIV.exe",
]

MODE_FULL = "full"
MODE_YDR_ONLY = "ydr_only"
MODE_YTYP_ONLY = "ytyp_only"

FONT_TITLE = ("Segoe UI", 20, "bold")
FONT_SUBTITLE = ("Segoe UI", 10)
FONT_LABEL = ("Segoe UI", 9)
FONT_MONO_ICON = ("Segoe UI Emoji", 16)


def load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    except Exception:
        pass


def find_openiv_default() -> str:
    for candidate in DEFAULT_OPENIV_LOCATIONS:
        if Path(candidate).exists():
            return candidate
    return ""


def sanitize_name(name: str) -> str:
    keep = [c if (c.isalnum() or c == "_") else "_" for c in name.strip().lower()]
    result = "".join(keep).strip("_")
    return result or "my_prop"


def rounded_rect(canvas, x1, y1, x2, y2, radius=14, **kwargs):
    points = [
        x1 + radius, y1,
        x2 - radius, y1,
        x2, y1,
        x2, y1 + radius,
        x2, y2 - radius,
        x2, y2,
        x2 - radius, y2,
        x1 + radius, y2,
        x1, y2,
        x1, y2 - radius,
        x1, y1 + radius,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


YTYP_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<CMapTypes>
  <extensions />
  <archetypes>
    <Item type="CBaseArchetypeDef">
      <lodDist value="{lod_dist}" />
      <flags value="32" />
      <specialAttribute value="0" />
      <bbMin x="{bb_min_x}" y="{bb_min_y}" z="{bb_min_z}" />
      <bbMax x="{bb_max_x}" y="{bb_max_y}" z="{bb_max_z}" />
      <bsCentre x="0.000000" y="0.000000" z="0.000000" />
      <bsRadius value="{bs_radius}" />
      <hdTextureDist value="5.000000" />
      <name>{prop_name}</name>
      <textureDictionary>{prop_name}</textureDictionary>
      <clipDictionary />
      <drawableDictionary>{prop_name}</drawableDictionary>
      <physicsDictionary>{prop_name}</physicsDictionary>
      <assetType>ASSET_TYPE_DRAWABLE</assetType>
      <assetName>{prop_name}</assetName>
      <extensions />
      <bonesTransforms />
    </Item>
  </archetypes>
  <name>{prop_name}</name>
  <dependencies />
  <compositeEntityTypes />
</CMapTypes>
"""

FXMANIFEST_TEMPLATE = """fx_version 'cerulean'
game 'gta5'

author '{author}'
description '{prop_name} - packaged with FiveM Prop Packager'

data_file 'DLC_ITYP_REQUEST' 'stream/{prop_name}.ytyp'

files {{
    'stream/{prop_name}.ydr',
    'stream/{prop_name}.ytyp',
}}
"""

# Keep this in sync with the repo's LICENSE file -- this copy is what
# ships inside the exe itself, so the terms travel with it even if
# someone shares just the .exe without the rest of the repo.
LICENSE_TEXT = """Copyright (c) 2026 .bluntman420. (Discord: .bluntman420.)

All Rights Reserved.

This software and all associated source code, executables, documentation,
and other files in this repository (collectively, the "Software") are the
exclusive property of the copyright holder identified above.

No permission is granted to any person to copy, modify, merge, publish,
distribute, sublicense, reverse-engineer, decompile, disassemble, rent,
lease, or sell copies of the Software, or to create derivative works
based on the Software, in whole or in part, in any form or by any means,
without the prior written consent of the copyright holder.

Downloading or viewing this repository does not grant any license or
right to the Software beyond the ability to view the source code as
published on GitHub.

Unauthorized use, copying, modification, or distribution of the Software
is strictly prohibited and may result in legal action.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE, AND NONINFRINGEMENT. IN NO EVENT SHALL
THE COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES, OR OTHER LIABILITY,
WHETHER IN AN ACTION OF CONTRACT, TORT, OR OTHERWISE, ARISING FROM, OUT OF,
OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

For licensing inquiries or permission requests, contact the copyright
holder directly (Discord: .bluntman420.).
"""


class PropPackagerApp(_BaseTk):
    def __init__(self):
        super().__init__()
        self.style = tb.Style(theme=THEME)
        self.colors = self.style.colors

        self.title(APP_NAME)
        self.geometry("760x800")
        self.minsize(680, 520)
        self.configure(background=self.colors.bg)

        self.cfg = load_config()

        self.mode = tk.StringVar(value=self.cfg.get("last_mode", MODE_FULL))

        self.odr_path = tk.StringVar(value=self.cfg.get("last_odr", ""))
        self.openiv_path = tk.StringVar(value=self.cfg.get("openiv_path", find_openiv_default()))
        self.watch_folder = tk.StringVar(value=self.cfg.get("watch_folder", ""))
        self.prop_name = tk.StringVar(value=self.cfg.get("last_prop_name", ""))
        self.output_root = tk.StringVar(value=self.cfg.get("last_output_root", ""))
        self.author = tk.StringVar(value=self.cfg.get("author", ""))

        self.ydr_save_as = tk.StringVar(value="")
        self.ytyp_save_as = tk.StringVar(value="")
        self.existing_ytyp = tk.StringVar(value="")

        self.lod_dist = tk.StringVar(value="500.000000")
        self.bb_min = tk.StringVar(value="-1.000000, -1.000000, -1.000000")
        self.bb_max = tk.StringVar(value="1.000000, 1.000000, 1.000000")
        self.bs_radius = tk.StringVar(value="1.500000")

        self.ydr_path = tk.StringVar(value="")
        self.watching = False
        self._watch_stop = threading.Event()
        self._drop_border_color = self.colors.border

        self._build_ui()
        self._apply_mode()
        self._setup_drag_and_drop()

    # ---------------------------------------------------------- UI build --
    def _build_ui(self):
        # ---- fixed header ----
        header = tb.Frame(self, padding=(24, 20, 24, 6))
        header.pack(fill="x")
        title_row = tb.Frame(header)
        title_row.pack(fill="x")
        tb.Label(title_row, text="\U0001F9E9  FiveM Prop Packager", font=FONT_TITLE).pack(side="left", anchor="w")
        tb.Button(
            title_row, text="\U0001F4DC  License", command=self._show_license, bootstyle="link",
        ).pack(side="right", anchor="e", pady=(6, 0))
        tb.Label(
            header, text="From a .odr export to a ready-to-drop FiveM resource.",
            font=FONT_SUBTITLE, bootstyle="secondary",
        ).pack(anchor="w", pady=(2, 0))

        # ---- fixed mode selector (segmented control) ----
        mode_bar = tb.Frame(self, padding=(24, 10, 24, 4))
        mode_bar.pack(fill="x")
        seg = tb.Frame(mode_bar)
        seg.pack(fill="x")
        modes = [
            (MODE_FULL, "\U0001F4E6  Build Resource"),
            (MODE_YDR_ONLY, "\U0001F4BE  Just the .ydr"),
            (MODE_YTYP_ONLY, "\U0001F4C4  Just the .ytyp"),
        ]
        for i, (val, label) in enumerate(modes):
            tb.Radiobutton(
                seg, text=label, variable=self.mode, value=val, command=self._apply_mode,
                bootstyle="primary-toolbutton",
            ).grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0), ipady=6)
            seg.columnconfigure(i, weight=1)

        # ---- fixed drop zone ----
        self.drop_zone = tk.Canvas(
            self, height=84, highlightthickness=0, bg=self.colors.bg, bd=0,
        )
        self.drop_zone.pack(fill="x", padx=24, pady=(12, 10))
        self.drop_zone.bind("<Configure>", lambda e: self._draw_drop_zone())

        # ---- scrollable body ----
        outer = tb.Frame(self)
        outer.pack(fill="both", expand=True, padx=(24, 12), pady=(0, 4))

        self._canvas = tk.Canvas(outer, highlightthickness=0, bg=self.colors.bg, bd=0)
        vsb = tb.Scrollbar(outer, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=vsb.set)
        self._canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.scroll_frame = tb.Frame(self._canvas)
        self._canvas_window = self._canvas.create_window((0, 0), window=self.scroll_frame, anchor="nw")
        self.scroll_frame.bind(
            "<Configure>", lambda e: self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        )
        self._canvas.bind(
            "<Configure>", lambda e: self._canvas.itemconfig(self._canvas_window, width=e.width)
        )
        self._canvas.bind_all(
            "<MouseWheel>", lambda e: self._canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
        )

        card_pad = {"fill": "x", "pady": (0, 14)}

        # ---- Step 1: source files (full, ydr_only) ----
        self.step1 = tb.Labelframe(
            self.scroll_frame, text="  \U0001F4C1  Step 1 \u00b7 Source files  ",
            bootstyle="secondary", padding=14,
        )
        self._path_row(self.step1, "OpenIV.exe:", self.openiv_path, self._browse_openiv)
        self._path_row(self.step1, ".odr file to import:", self.odr_path, self._browse_odr)

        # ---- Step 2: OpenIV convert + watch (full, ydr_only) ----
        self.step2 = tb.Labelframe(
            self.scroll_frame,
            text="  \U0001F6E0\uFE0F  Step 2 \u00b7 Convert in OpenIV  ",
            bootstyle="secondary", padding=14,
        )
        self._path_row(self.step2, "Folder to watch for exported .ydr:", self.watch_folder, self._browse_watch_folder)

        instructions = (
            "1. Click \u201cLaunch OpenIV & Copy .odr Path\u201d.\n"
            "2. In OpenIV: enable Edit Mode, navigate into an RPF folder,\n"
            "    right-click \u2192 Import, paste the .odr path (Ctrl+V), confirm.\n"
            "3. Right-click the imported entry \u2192 Export, save the .ydr into\n"
            "    the watch folder above.\n"
            "This tool detects the new .ydr automatically and continues."
        )
        tb.Label(self.step2, text=instructions, justify="left", bootstyle="secondary", font=FONT_LABEL).pack(
            anchor="w", padx=2, pady=(4, 10)
        )

        btn_row = tb.Frame(self.step2)
        btn_row.pack(fill="x", pady=(0, 2))
        tb.Button(
            btn_row, text="\U0001F6E0\uFE0F  Launch OpenIV & Copy .odr Path",
            command=self._launch_openiv, bootstyle="primary",
        ).pack(side="left")
        self.watch_btn = tb.Button(
            btn_row, text="\u25B6  Start Watching for .ydr",
            command=self._toggle_watch, bootstyle="info",
        )
        self.watch_btn.pack(side="left", padx=8)

        self.watch_status = tb.Label(self.step2, text="Not watching.", bootstyle="secondary", font=FONT_LABEL)
        self.watch_status.pack(anchor="w", pady=(8, 2))

        # ---- Step 3: archetype details (full, ytyp_only) ----
        self.step3 = tb.Labelframe(
            self.scroll_frame,
            text="  \U0001F9F1  Step 3 \u00b7 Prop / archetype details  ",
            bootstyle="secondary", padding=14,
        )
        self._entry_row(self.step3, "Prop / resource name:", self.prop_name)
        self._entry_row(self.step3, "LOD distance:", self.lod_dist)
        self._entry_row(self.step3, "Bounding box min (x,y,z):", self.bb_min)
        self._entry_row(self.step3, "Bounding box max (x,y,z):", self.bb_max)
        self._entry_row(self.step3, "Bounding sphere radius:", self.bs_radius)

        # ---- Step 4: three different bodies depending on mode ----
        self.step4 = tb.Labelframe(
            self.scroll_frame, text="  \U0001F3C1  Step 4 \u00b7 Finish  ",
            bootstyle="primary", padding=14,
        )

        # -- full mode body --
        self.step4_full = tb.Frame(self.step4)
        self._path_row(self.step4_full, "Detected .ydr:", self.ydr_path, None, readonly=True)
        self._entry_row(self.step4_full, "Author (fxmanifest, optional):", self.author)
        self._path_row(
            self.step4_full, "Output folder (resource is created here):",
            self.output_root, self._browse_output_root,
        )
        self._path_row(
            self.step4_full, "Existing .ytyp to use (optional, skips generating one):",
            self.existing_ytyp, self._browse_existing_ytyp,
        )
        full_btn_row = tb.Frame(self.step4_full)
        full_btn_row.pack(fill="x", pady=(10, 2))
        tb.Button(
            full_btn_row, text="\U0001F4E6  Build Resource",
            command=self._build_resource, bootstyle="success",
        ).pack(side="left")

        # -- ydr-only mode body --
        self.step4_ydr = tb.Frame(self.step4)
        self._path_row(self.step4_ydr, "Detected .ydr:", self.ydr_path, self._browse_existing_ydr)
        self._path_row(self.step4_ydr, "Save .ydr as:", self.ydr_save_as, self._browse_ydr_save_as)
        tb.Button(
            self.step4_ydr, text="\U0001F4BE  Save .ydr", command=self._save_ydr_only, bootstyle="success",
        ).pack(anchor="e", pady=(10, 2))

        # -- ytyp-only mode body --
        self.step4_ytyp = tb.Frame(self.step4)
        self._path_row(self.step4_ytyp, "Save .ytyp as:", self.ytyp_save_as, self._browse_ytyp_save_as)
        tb.Button(
            self.step4_ytyp, text="\U0001F4C4  Generate .ytyp", command=self._save_ytyp_only, bootstyle="success",
        ).pack(anchor="e", pady=(10, 2))

        self.step1.pack(**card_pad)
        self.step2.pack(**card_pad)
        self.step3.pack(**card_pad)
        self.step4.pack(**card_pad)

        # ---- status card (hidden until there's something to show) ----
        self.status_card = tk.Frame(self.scroll_frame, bg=self.colors.inputbg)
        self.status_accent = tk.Frame(self.status_card, width=4, bg=self.colors.success)
        self.status_accent.pack(side="left", fill="y")
        self.status_icon = tk.Label(
            self.status_card, text="", font=FONT_MONO_ICON, bg=self.colors.inputbg, fg=self.colors.fg,
        )
        self.status_icon.pack(side="left", padx=(12, 8), pady=12)
        self.status_label = tk.Label(
            self.status_card, text="", wraplength=560, justify="left",
            bg=self.colors.inputbg, fg=self.colors.fg, font=FONT_LABEL,
        )
        self.status_label.pack(side="left", fill="both", expand=True, pady=12, padx=(0, 14))

    def _path_row(self, parent, label, var, browse_cmd, readonly=False):
        row = tb.Frame(parent)
        row.pack(fill="x", pady=5)
        tb.Label(row, text=label, width=34, font=FONT_LABEL, bootstyle="secondary").pack(side="left")
        entry = tb.Entry(row, textvariable=var, state="readonly" if readonly else "normal")
        entry.pack(side="left", fill="x", expand=True, padx=8)
        if browse_cmd:
            tb.Button(row, text="Browse\u2026", command=browse_cmd, bootstyle="outline-secondary").pack(side="left")
        return row

    def _entry_row(self, parent, label, var):
        row = tb.Frame(parent)
        row.pack(fill="x", pady=5)
        tb.Label(row, text=label, width=34, font=FONT_LABEL, bootstyle="secondary").pack(side="left")
        tb.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True, padx=8)
        return row

    # -------------------------------------------------------- drop zone --
    def _draw_drop_zone(self, border_color=None, active=False):
        c = self.drop_zone
        c.delete("all")
        w = max(c.winfo_width(), 200)
        h = 84
        border_color = border_color or self._drop_border_color
        fill = self.colors.inputbg if active else ""
        rounded_rect(c, 3, 3, w - 3, h - 3, radius=16, outline=border_color, width=2, dash=(6, 4), fill=fill)

        if _DND_AVAILABLE:
            icon = "\u2B07\uFE0F" if active else "\U0001F4E5"
            text = "Drop it!" if active else "Drag & drop a .odr, .ydr, or .ytyp file here"
        else:
            icon = "\U0001F4E5"
            text = "Drag-and-drop unavailable in this build \u2014 drop the file onto the .exe icon instead"

        text_color = self.colors.fg if active else self.colors.secondary
        c.create_text(w // 2, h // 2 - 12, text=icon, font=FONT_MONO_ICON, fill=text_color)
        c.create_text(w // 2, h // 2 + 16, text=text, font=FONT_LABEL, fill=text_color)

    # -------------------------------------------------------------- mode --
    def _apply_mode(self):
        mode = self.mode.get()

        for frame in (self.step1, self.step2, self.step3, self.step4):
            frame.pack_forget()
        for body in (self.step4_full, self.step4_ydr, self.step4_ytyp):
            body.pack_forget()

        card_pad = {"fill": "x", "pady": (0, 14)}

        if mode == MODE_FULL:
            self.step1.pack(**card_pad)
            self.step2.pack(**card_pad)
            self.step3.pack(**card_pad)
            self.step4.config(text="  \U0001F4E6  Step 4 \u00b7 Build the resource  ")
            self.step4.pack(**card_pad)
            self.step4_full.pack(fill="x")

        elif mode == MODE_YDR_ONLY:
            self.step1.pack(**card_pad)
            self.step2.pack(**card_pad)
            self.step4.config(text="  \U0001F4BE  Step 3 \u00b7 Save the .ydr  ")
            self.step4.pack(**card_pad)
            self.step4_ydr.pack(fill="x")

        elif mode == MODE_YTYP_ONLY:
            self.step3.pack(**card_pad)
            self.step4.config(text="  \U0001F4C4  Step 4 \u00b7 Generate the .ytyp  ")
            self.step4.pack(**card_pad)
            self.step4_ytyp.pack(fill="x")

        self._clear_status()

    # ------------------------------------------------------------ status --
    def _set_status(self, text: str, kind: str = "success"):
        color, icon = {
            "success": (self.colors.success, "\u2705"),
            "info": (self.colors.info, "\u2139\uFE0F"),
            "error": (self.colors.danger, "\u26A0\uFE0F"),
        }.get(kind, (self.colors.success, "\u2705"))
        self.status_accent.configure(bg=color)
        self.status_icon.configure(text=icon)
        self.status_label.configure(text=text)
        self.status_card.pack(fill="x", pady=(2, 20))

    def _clear_status(self):
        self.status_card.pack_forget()

    def _confirm(self, message: str) -> bool:
        return Messagebox.yesno(message, APP_NAME, parent=self) == "Yes"

    def _show_license(self):
        win = tk.Toplevel(self)
        win.title(f"{APP_NAME} — License")
        win.configure(background=self.colors.bg)
        win.geometry("620x520")
        win.minsize(420, 320)
        win.transient(self)

        body = tb.Frame(win, padding=16)
        body.pack(fill="both", expand=True)

        tb.Label(body, text="License — All Rights Reserved", font=("Segoe UI", 13, "bold")).pack(
            anchor="w", pady=(0, 10)
        )

        text_frame = tb.Frame(body)
        text_frame.pack(fill="both", expand=True)
        scrollbar = tb.Scrollbar(text_frame, orient="vertical")
        text_widget = tk.Text(
            text_frame, wrap="word", yscrollcommand=scrollbar.set,
            bg=self.colors.inputbg, fg=self.colors.fg, insertbackground=self.colors.fg,
            relief="flat", padx=10, pady=10, font=FONT_LABEL,
        )
        scrollbar.configure(command=text_widget.yview)
        text_widget.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        text_widget.insert("1.0", LICENSE_TEXT)
        text_widget.configure(state="disabled")

        tb.Button(body, text="Close", command=win.destroy, bootstyle="secondary").pack(
            anchor="e", pady=(12, 0)
        )

        win.grab_set()

    # ------------------------------------------------------------ browse --
    def _browse_openiv(self):
        p = filedialog.askopenfilename(title="Locate OpenIV.exe", filetypes=[("OpenIV.exe", "OpenIV.exe")])
        if p:
            self.openiv_path.set(p)

    def _browse_odr(self):
        p = filedialog.askopenfilename(title="Select .odr file", filetypes=[(".odr files", "*.odr")])
        if p:
            self.odr_path.set(p)
            if not self.prop_name.get():
                self.prop_name.set(sanitize_name(Path(p).stem))

    def _browse_watch_folder(self):
        p = filedialog.askdirectory(title="Choose a folder to export the .ydr into")
        if p:
            self.watch_folder.set(p)

    def _browse_output_root(self):
        p = filedialog.askdirectory(title="Choose where to create the resource folder")
        if p:
            self.output_root.set(p)

    def _browse_existing_ydr(self):
        p = filedialog.askopenfilename(title="Select an existing .ydr file", filetypes=[(".ydr files", "*.ydr")])
        if p:
            self.ydr_path.set(p)
            if not self.ydr_save_as.get():
                self.ydr_save_as.set(str(Path(p).with_name(Path(p).name)))

    def _browse_ydr_save_as(self):
        default_name = Path(self.ydr_path.get()).name if self.ydr_path.get() else "prop.ydr"
        p = filedialog.asksaveasfilename(
            title="Save .ydr as", defaultextension=".ydr", initialfile=default_name,
            filetypes=[(".ydr files", "*.ydr")],
        )
        if p:
            self.ydr_save_as.set(p)

    def _browse_existing_ytyp(self):
        p = filedialog.askopenfilename(title="Select an existing .ytyp file", filetypes=[(".ytyp files", "*.ytyp")])
        if p:
            self.existing_ytyp.set(p)

    def _browse_ytyp_save_as(self):
        default_name = f"{sanitize_name(self.prop_name.get() or 'prop')}.ytyp"
        p = filedialog.asksaveasfilename(
            title="Save .ytyp as", defaultextension=".ytyp", initialfile=default_name,
            filetypes=[(".ytyp files", "*.ytyp")],
        )
        if p:
            self.ytyp_save_as.set(p)

    # --------------------------------------------------------- OpenIV UX --
    def _launch_openiv(self):
        exe = self.openiv_path.get().strip()
        odr = self.odr_path.get().strip()

        if not exe or not Path(exe).exists():
            Messagebox.show_error("Set a valid path to OpenIV.exe first.", APP_NAME, parent=self)
            return
        if not odr:
            Messagebox.show_error("Choose a .odr file first.", APP_NAME, parent=self)
            return

        try:
            self.clipboard_clear()
            self.clipboard_append(odr)
        except Exception:
            pass

        try:
            subprocess.Popen([exe], cwd=str(Path(exe).parent))
        except Exception as exc:
            Messagebox.show_error(f"Could not launch OpenIV:\n{exc}", APP_NAME, parent=self)
            return

        self._bring_openiv_to_front()

        Messagebox.show_info(
            "OpenIV is launching and the .odr path is on your clipboard.\n\n"
            "In OpenIV: enable Edit Mode, navigate to a target folder in Edit\n"
            "Mode, right-click \u2192 Import, paste (Ctrl+V) the file path, and\n"
            "confirm the import.\n\n"
            "Then right-click the new entry \u2192 Export, and export the .ydr\n"
            "into the watch folder you chose in Step 2.",
            APP_NAME, parent=self,
        )

    def _bring_openiv_to_front(self):
        # Best-effort window activation. OpenIV has no automation API, so this
        # only brings the window forward -- it does not click any menus, since
        # OpenIV's UI layout is not something we can safely assume or script.
        try:
            import pywinauto  # noqa: F401
            from pywinauto import Desktop

            for _ in range(10):
                time.sleep(0.5)
                windows = Desktop(backend="uia").windows()
                for w in windows:
                    try:
                        if "openiv" in (w.window_text() or "").lower():
                            w.set_focus()
                            return
                    except Exception:
                        continue
        except Exception:
            pass  # pywinauto not available or window not found yet -- non-fatal

    # ------------------------------------------------------- drag & drop --
    def _setup_drag_and_drop(self):
        self._draw_drop_zone()
        if not _DND_AVAILABLE:
            return
        for widget in (self, self.drop_zone):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_drop)

        self.drop_zone.dnd_bind("<<DropEnter>>", self._on_drop_enter)
        self.drop_zone.dnd_bind("<<DropLeave>>", self._on_drop_leave)

    def _on_drop_enter(self, event):
        self._drop_border_color = self.colors.primary
        self._draw_drop_zone(border_color=self.colors.primary, active=True)

    def _on_drop_leave(self, event):
        self._drop_border_color = self.colors.border
        self._draw_drop_zone()

    def _on_drop(self, event):
        self._drop_border_color = self.colors.border
        self._draw_drop_zone()
        paths = self._split_dnd_paths(event.data)
        self._handle_dropped_files(paths)

    @staticmethod
    def _split_dnd_paths(data: str):
        # tkdnd wraps paths containing spaces in {curly braces}; split on that.
        paths = []
        buf = ""
        in_brace = False
        for ch in data:
            if ch == "{":
                in_brace = True
            elif ch == "}":
                in_brace = False
                paths.append(buf)
                buf = ""
            elif ch == " " and not in_brace:
                if buf:
                    paths.append(buf)
                    buf = ""
            else:
                buf += ch
        if buf:
            paths.append(buf)
        return paths

    def _handle_dropped_files(self, paths):
        handled_any = False
        for raw in paths:
            p = raw.strip()
            if not p or not Path(p).exists():
                continue
            ext = Path(p).suffix.lower()
            if ext == ".odr":
                self._handle_drop_odr(p)
                handled_any = True
            elif ext == ".ydr":
                self._handle_drop_ydr(p)
                handled_any = True
            elif ext == ".ytyp":
                self._handle_drop_ytyp(p)
                handled_any = True
            else:
                Messagebox.show_warning(
                    f"Don't know what to do with:\n{p}\n\nExpected a .odr, .ydr, or .ytyp file.",
                    APP_NAME, parent=self,
                )
        if handled_any:
            self._save_state()

    def _handle_drop_odr(self, p: str):
        if self.mode.get() == MODE_YTYP_ONLY:
            self.mode.set(MODE_FULL)
            self._apply_mode()

        self.odr_path.set(p)
        if not self.prop_name.get():
            self.prop_name.set(sanitize_name(Path(p).stem))

        if not self.watch_folder.get():
            Messagebox.show_info(
                f".odr loaded:\n{p}\n\nChoose a folder for OpenIV to export the .ydr into \u2014 "
                "OpenIV will then launch automatically.",
                APP_NAME, parent=self,
            )
            self._browse_watch_folder()
            if not self.watch_folder.get():
                return

        if self.openiv_path.get().strip() and Path(self.openiv_path.get().strip()).exists():
            self._launch_openiv()
        else:
            Messagebox.show_info(
                f".odr loaded:\n{p}\n\nSet your OpenIV.exe path, then click "
                "\u2018Launch OpenIV & Copy .odr Path\u2019.",
                APP_NAME, parent=self,
            )

    def _handle_drop_ydr(self, p: str):
        if self.mode.get() == MODE_YTYP_ONLY:
            self.mode.set(MODE_FULL)
            self._apply_mode()

        self.ydr_path.set(p)
        if not self.prop_name.get():
            self.prop_name.set(sanitize_name(Path(p).stem))
        if self.mode.get() == MODE_YDR_ONLY and not self.ydr_save_as.get():
            self.ydr_save_as.set(p)

        Messagebox.show_info(f".ydr loaded:\n{p}\n\nReady for the next step.", APP_NAME, parent=self)

    def _handle_drop_ytyp(self, p: str):
        self.existing_ytyp.set(p)
        if self.mode.get() == MODE_YTYP_ONLY:
            Messagebox.show_info(
                f".ytyp loaded:\n{p}\n\nThis mode generates a new .ytyp \u2014 switch to "
                "\u2018Build Resource\u2019 to use this existing file instead.",
                APP_NAME, parent=self,
            )
            return
        Messagebox.show_info(
            f".ytyp loaded:\n{p}\n\nWill be copied into the resource instead of generating one.",
            APP_NAME, parent=self,
        )

    # ------------------------------------------------------------- watch --
    def _toggle_watch(self):
        if self.watching:
            self._watch_stop.set()
            self.watching = False
            self.watch_btn.configure(text="\u25B6  Start Watching for .ydr", bootstyle="info")
            self.watch_status.config(text="Watching stopped.")
            return

        folder = self.watch_folder.get().strip()
        if not folder or not Path(folder).is_dir():
            Messagebox.show_error("Choose a valid folder to watch first.", APP_NAME, parent=self)
            return

        self._watch_stop.clear()
        self.watching = True
        self.watch_btn.configure(text="\u23F9  Stop Watching", bootstyle="danger")
        self.watch_status.config(text="Watching for a new .ydr file\u2026")

        existing = {p.name for p in Path(folder).glob("*.ydr")}
        thread = threading.Thread(target=self._watch_loop, args=(folder, existing), daemon=True)
        thread.start()

    def _watch_loop(self, folder, existing_names):
        folder_path = Path(folder)
        while not self._watch_stop.is_set():
            try:
                for p in folder_path.glob("*.ydr"):
                    if p.name not in existing_names:
                        size1 = p.stat().st_size
                        time.sleep(0.8)
                        if not p.exists():
                            continue
                        size2 = p.stat().st_size
                        if size1 == size2:
                            self.after(0, self._on_ydr_detected, str(p))
                            return
            except Exception:
                pass
            time.sleep(1.0)

    def _on_ydr_detected(self, ydr_path: str):
        self.watching = False
        self._watch_stop.set()
        self.watch_btn.configure(text="\u25B6  Start Watching for .ydr", bootstyle="info")
        self.watch_status.config(text=f"Detected: {ydr_path}")
        self.ydr_path.set(ydr_path)
        if not self.prop_name.get():
            self.prop_name.set(sanitize_name(Path(ydr_path).stem))
        if self.mode.get() == MODE_YDR_ONLY and not self.ydr_save_as.get():
            self.ydr_save_as.set(str(Path(ydr_path).with_name(Path(ydr_path).name)))
        Messagebox.show_info(f"Found exported .ydr:\n{ydr_path}\n\nContinue to the next step.", APP_NAME, parent=self)

    # ---------------------------------------------------------- generate --
    def _parse_xyz(self, text: str):
        parts = [p.strip() for p in text.split(",")]
        if len(parts) != 3:
            raise ValueError("expected 'x, y, z'")
        return tuple(f"{float(p):.6f}" for p in parts)

    def _read_archetype_fields(self):
        bb_min = self._parse_xyz(self.bb_min.get())
        bb_max = self._parse_xyz(self.bb_max.get())
        lod = f"{float(self.lod_dist.get()):.6f}"
        radius = f"{float(self.bs_radius.get()):.6f}"
        return bb_min, bb_max, lod, radius

    def _save_ydr_only(self):
        src = self.ydr_path.get().strip()
        dest = self.ydr_save_as.get().strip()

        if not src or not Path(src).exists():
            Messagebox.show_error("No .ydr detected/selected yet.", APP_NAME, parent=self)
            return
        if not dest:
            Messagebox.show_error("Choose where to save the .ydr.", APP_NAME, parent=self)
            return

        try:
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
        except Exception as exc:
            Messagebox.show_error(f"Failed to save .ydr:\n{exc}", APP_NAME, parent=self)
            return

        self._save_state()
        self._set_status(f"Saved .ydr to:\n{dest}")
        try:
            os.startfile(str(Path(dest).parent))  # noqa: S606
        except Exception:
            pass

    def _save_ytyp_only(self):
        prop_raw = self.prop_name.get().strip()
        dest = self.ytyp_save_as.get().strip()

        if not prop_raw:
            Messagebox.show_error("Enter a prop / resource name.", APP_NAME, parent=self)
            return
        if not dest:
            Messagebox.show_error("Choose where to save the .ytyp.", APP_NAME, parent=self)
            return

        try:
            bb_min, bb_max, lod, radius = self._read_archetype_fields()
        except ValueError as exc:
            Messagebox.show_error(f"Check your numeric fields: {exc}", APP_NAME, parent=self)
            return

        prop_name = sanitize_name(prop_raw)
        ytyp_xml = YTYP_TEMPLATE.format(
            prop_name=prop_name,
            lod_dist=lod,
            bb_min_x=bb_min[0], bb_min_y=bb_min[1], bb_min_z=bb_min[2],
            bb_max_x=bb_max[0], bb_max_y=bb_max[1], bb_max_z=bb_max[2],
            bs_radius=radius,
        )

        try:
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_text(ytyp_xml, encoding="utf-8")
        except Exception as exc:
            Messagebox.show_error(f"Failed to write .ytyp:\n{exc}", APP_NAME, parent=self)
            return

        self._save_state()
        self._set_status(f"Generated .ytyp at:\n{dest}")
        try:
            os.startfile(str(Path(dest).parent))  # noqa: S606
        except Exception:
            pass

    def _build_resource(self):
        ydr = self.ydr_path.get().strip()
        prop_raw = self.prop_name.get().strip()
        out_root = self.output_root.get().strip()
        existing_ytyp = self.existing_ytyp.get().strip()
        use_existing_ytyp = bool(existing_ytyp) and Path(existing_ytyp).exists()

        if not ydr or not Path(ydr).exists():
            Messagebox.show_error(
                "No .ydr detected yet. Complete Step 2 first, or drag one onto the window.", APP_NAME, parent=self
            )
            return
        if not prop_raw:
            Messagebox.show_error("Enter a prop / resource name.", APP_NAME, parent=self)
            return
        if not out_root or not Path(out_root).is_dir():
            Messagebox.show_error("Choose an output folder.", APP_NAME, parent=self)
            return

        bb_min = bb_max = lod = radius = None
        if not use_existing_ytyp:
            try:
                bb_min, bb_max, lod, radius = self._read_archetype_fields()
            except ValueError as exc:
                Messagebox.show_error(f"Check your numeric fields: {exc}", APP_NAME, parent=self)
                return

        prop_name = sanitize_name(prop_raw)
        resource_dir = Path(out_root) / prop_name
        stream_dir = resource_dir / "stream"

        if resource_dir.exists():
            if not self._confirm(f"'{resource_dir}' already exists. Overwrite its stream files?"):
                return

        try:
            stream_dir.mkdir(parents=True, exist_ok=True)

            dest_ydr = stream_dir / f"{prop_name}.ydr"
            dest_ydr.write_bytes(Path(ydr).read_bytes())

            if use_existing_ytyp:
                (stream_dir / f"{prop_name}.ytyp").write_bytes(Path(existing_ytyp).read_bytes())
            else:
                ytyp_xml = YTYP_TEMPLATE.format(
                    prop_name=prop_name,
                    lod_dist=lod,
                    bb_min_x=bb_min[0], bb_min_y=bb_min[1], bb_min_z=bb_min[2],
                    bb_max_x=bb_max[0], bb_max_y=bb_max[1], bb_max_z=bb_max[2],
                    bs_radius=radius,
                )
                (stream_dir / f"{prop_name}.ytyp").write_text(ytyp_xml, encoding="utf-8")

            fxmanifest = FXMANIFEST_TEMPLATE.format(
                prop_name=prop_name, author=self.author.get().strip() or "unknown"
            )
            (resource_dir / "fxmanifest.lua").write_text(fxmanifest, encoding="utf-8")

        except Exception as exc:
            Messagebox.show_error(f"Failed to build resource:\n{exc}", APP_NAME, parent=self)
            return

        self._save_state()

        self._set_status(
            f"Built at:\n{resource_dir}\n\n"
            "Now open CodeWalker and place the prop to build your .ymap."
        )
        try:
            os.startfile(str(resource_dir))  # noqa: S606
        except Exception:
            pass

    def _save_state(self):
        self.cfg.update(
            {
                "last_mode": self.mode.get(),
                "openiv_path": self.openiv_path.get().strip(),
                "watch_folder": self.watch_folder.get().strip(),
                "last_odr": self.odr_path.get().strip(),
                "last_prop_name": self.prop_name.get().strip(),
                "last_output_root": self.output_root.get().strip(),
                "author": self.author.get().strip(),
            }
        )
        save_config(self.cfg)

    def destroy(self):
        self._watch_stop.set()
        self._save_state()
        super().destroy()


def main():
    app = PropPackagerApp()
    dropped_via_argv = sys.argv[1:]
    if dropped_via_argv:
        app.after(300, lambda: app._handle_dropped_files(dropped_via_argv))
    app.mainloop()


if __name__ == "__main__":
    main()
