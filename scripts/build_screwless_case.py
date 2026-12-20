# -*- coding: utf-8 -*-
"""
Screwless (Tool-Free Snap-Fit) SolidWorks 2026 builder for Damiao DM-MC02 (H723),
derived directly from the official shells with ALL v4 improvements preserved:
  - Flat filled top plate (no jagged half-cut "达妙科技" text)
  - MCU heatsink window (15.4 x 14.8 mm)
  - 2x12 IO header window (5.9 x 11.2 mm)
  - WS2812 RGB LED window (Ø3.4 mm)
  - BOOT0 DFU pads slot (3.2 x 4.4 mm)
  - 3x Buzzer sound/vent slots
  - Widened UART7 / CAN3+UART10 / CAN1 / CAN2 openings
  - +Y USB-C/RS485 open side (fragile 0.75 mm pillar removed)
  - +X PWM+SBUS/DBUS edge relief
  - Back shell stray Surface-Imported1 permanently deleted (0 sheet bodies!)
  - Back floor reinforced +0.60 mm outward (1.60 mm total)
  - 5x Rear MCU & buck-inductor cooling vents
  - Rear 24-pin DCMI FPC1 ribbon slot (15.2 x 4.0 mm, support-free)

NEW Screwless Features (0 screws, 0 nuts, 0 tools, 100% support-free FDM!):
  - 4 low-profile external cantilever snap latches on solid +Y / -Y wall sections
    (h = 1.20 mm, L = 9.00 mm, delta = 0.42 mm -> max bending strain = 0.93%, 45-deg root gusset & release lip)
  - 4 chamfered outward catch lugs on Front shell (preserves full 1.50 mm wall thickness)
  - 4 symmetrical PCB locating pegs + alignment pins on Back shell (Ø2.10 base / Ø1.70 pin)
  - 4 symmetrical internal hold-down pillars on Front shell (R = 2.00 mm, Ø2.10 socket)
  - Shallow 0.35 mm inner floor relief pocket under rear 6R8 buck inductor (L3)
  - Raised +X U13 opening ceiling (4.50 mm) & widened +X PWM edge relief (Y=[0.85, 14.55])
  - Top/bottom outer screw holes cleanly plugged flat

Place Damiao official front_shell_official.sldprt and back_shell_official.sldprt under ./official/.
Outputs under ./build_out/toolfree/
"""

from __future__ import annotations

import math
import os
import sys
import traceback
from pathlib import Path

import pythoncom
import win32com.client
from win32com.client import VARIANT

MM = 0.001

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL = ROOT / "official"
OUT = ROOT / "build_out" / "toolfree"
OUT.mkdir(parents=True, exist_ok=True)
LOG_PATH = OUT / "build_log.txt"

TEMPLATE_PART = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2026\templates\gb_part.prtdot"
TEMPLATE_ASM = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2026\templates\gb_assembly.asmdot"

# 4 Snap-fit X zones (assembly / front X_f coordinates, clear of ALL connectors!)
#   Left (+Y & -Y):  7.0 mm wide, well left of USB-C (-8.0) and RESET (-9.0)
#   Right (+Y & -Y): 3.4 mm wide, clear of USART1 (23.5), SWD (23.5), and corner fillet (27.7)
SNAP_X_RANGES = [(-22.50, -15.50), (24.00, 27.40)]


class Logger:
    def __init__(self, path: Path):
        self._f = open(path, "w", encoding="utf-8")

    def log(self, msg: str):
        print(msg, flush=True)
        self._f.write(msg + "\n")
        self._f.flush()

    def close(self):
        self._f.close()


def com_call(obj, name: str, *args):
    if hasattr(obj, "_FlagAsMethod"):
        obj._FlagAsMethod(name)
    return getattr(obj, name)(*args)


def connect_sw(logger: Logger):
    try:
        sw = win32com.client.GetActiveObject("SldWorks.Application")
    except Exception:
        sw = win32com.client.Dispatch("SldWorks.Application")
    sw.Visible = True
    logger.log(f"Connected to SolidWorks revision: {com_call(sw, 'RevisionNumber')}")
    com_call(sw, "SetUserPreferenceToggle", 10, False)
    com_call(sw, "SetUserPreferenceIntegerValue", 211, 0)  # mm
    com_call(sw, "SetUserPreferenceToggle", 69, True)      # Binary STL
    com_call(sw, "SetUserPreferenceToggle", 70, False)
    com_call(sw, "SetUserPreferenceToggle", 71, True)
    com_call(sw, "SetUserPreferenceIntegerValue", 78, 2)   # Fine quality
    return sw


def resolve_template(sw, pref_id: int, fallback: str) -> str:
    tpl = com_call(sw, "GetUserPreferenceStringValue", pref_id)
    if tpl and os.path.isfile(tpl):
        return tpl
    if os.path.isfile(fallback):
        return fallback
    raise FileNotFoundError(f"Template not found (pref={pref_id}, fallback={fallback})")


def get_default_planes(doc):
    planes = []
    feat = com_call(doc, "FirstFeature")
    while feat is not None and len(planes) < 3:
        if com_call(feat, "GetTypeName2") == "RefPlane":
            planes.append(feat)
        feat = com_call(feat, "GetNextFeature")
    if len(planes) < 3:
        raise RuntimeError(f"Expected 3 default planes, found {len(planes)}")
    return planes


def start_sketch_on_plane(doc, plane_feat):
    com_call(doc, "ClearSelection2", True)
    if not com_call(plane_feat, "Select2", False, 0):
        raise RuntimeError(f"Failed to select plane {plane_feat.Name}")
    skm = doc.SketchManager
    skm.AddToDB = True
    skm.DisplayWhenAdded = False
    com_call(skm, "InsertSketch", True)
    return skm, skm.ActiveSketch


def finish_sketch(skm):
    skm.AddToDB = False
    skm.DisplayWhenAdded = True
    com_call(skm, "InsertSketch", True)


def world_to_sketch(sw, sketch, x_mm: float, y_mm: float, z_mm: float):
    mu = com_call(sw, "GetMathUtility")
    xform = sketch.ModelToSketchTransform
    pt = com_call(mu, "CreatePoint", VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [x_mm * MM, y_mm * MM, z_mm * MM]))
    arr = com_call(pt, "MultiplyTransform", xform).ArrayData
    return float(arr[0]), float(arr[1]), 0.0


def sk_poly_world(sw, skm, sketch, pts3d: list[tuple[float, float, float]]):
    spts = [world_to_sketch(sw, sketch, *p) for p in pts3d]
    for i in range(len(spts)):
        a, b = spts[i], spts[(i + 1) % len(spts)]
        com_call(skm, "CreateLine", a[0], a[1], 0.0, b[0], b[1], 0.0)


def sk_rounded_rect_xy(skm, x1: float, y1: float, x2: float, y2: float, r: float):
    if x1 > x2:
        x1, x2 = x2, x1
    if y1 > y2:
        y1, y2 = y2, y1
    r = min(r, (x2 - x1) * 0.49, (y2 - y1) * 0.49)
    if r <= 1e-4:
        com_call(skm, "CreateCornerRectangle", x1 * MM, y1 * MM, 0.0, x2 * MM, y2 * MM, 0.0)
        return
    c45 = r * (1.0 - math.sqrt(0.5))
    com_call(skm, "CreateLine", (x1 + r) * MM, y1 * MM, 0.0, (x2 - r) * MM, y1 * MM, 0.0)
    com_call(skm, "CreateLine", x2 * MM, (y1 + r) * MM, 0.0, x2 * MM, (y2 - r) * MM, 0.0)
    com_call(skm, "CreateLine", (x2 - r) * MM, y2 * MM, 0.0, (x1 + r) * MM, y2 * MM, 0.0)
    com_call(skm, "CreateLine", x1 * MM, (y2 - r) * MM, 0.0, x1 * MM, (y1 + r) * MM, 0.0)
    com_call(skm, "Create3PointArc", (x2 - r) * MM, y1 * MM, 0.0, x2 * MM, (y1 + r) * MM, 0.0, (x2 - c45) * MM, (y1 + c45) * MM, 0.0)
    com_call(skm, "Create3PointArc", x2 * MM, (y2 - r) * MM, 0.0, (x2 - r) * MM, y2 * MM, 0.0, (x2 - c45) * MM, (y2 - c45) * MM, 0.0)
    com_call(skm, "Create3PointArc", (x1 + r) * MM, y2 * MM, 0.0, x1 * MM, (y2 - r) * MM, 0.0, (x1 + c45) * MM, (y2 - c45) * MM, 0.0)
    com_call(skm, "Create3PointArc", x1 * MM, (y1 + r) * MM, 0.0, (x1 + r) * MM, y1 * MM, 0.0, (x1 + c45) * MM, (y1 + c45) * MM, 0.0)


def sk_circle_xy(skm, cx: float, cy: float, r: float):
    com_call(skm, "CreateCircleByRadius", cx * MM, cy * MM, 0.0, r * MM)


def get_plane_normal_axis_sign(sw, doc, plane_feat, axis_idx: int) -> int:
    skm, sketch = start_sketch_on_plane(doc, plane_feat)
    mu = com_call(sw, "GetMathUtility")
    xform = sketch.ModelToSketchTransform
    p0 = com_call(com_call(mu, "CreatePoint", VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [0.0, 0.0, 0.0])), "MultiplyTransform", xform).ArrayData
    vec = [0.0, 0.0, 0.0]
    vec[axis_idx] = 0.01
    p1 = com_call(com_call(mu, "CreatePoint", VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, vec)), "MultiplyTransform", xform).ArrayData
    finish_sketch(skm)
    return 1 if (p1[2] - p0[2]) >= 0 else -1


def calibrate_sw_signs(sw, tpl_part: str, logger: Logger) -> dict[str, int]:
    doc = com_call(sw, "NewDocument", tpl_part, 0, 0.0, 0.0)
    try:
        front, top, right = get_default_planes(doc)
        fz = get_plane_normal_axis_sign(sw, doc, front, 2)
        ty = get_plane_normal_axis_sign(sw, doc, top, 1)
        rx = get_plane_normal_axis_sign(sw, doc, right, 0)

        skm, _ = start_sketch_on_plane(doc, front)
        sk_rounded_rect_xy(skm, -5.0, -5.0, 5.0, 5.0, 0.0)
        finish_sketch(skm)
        com_call(
            doc.FeatureManager, "FeatureExtrusion2",
            True, False, False, 0, 0, 2.0 * MM, 0.0,
            False, False, False, False, 0.0, 0.0,
            False, False, False, False, True, True, True,
            3, 10.0 * MM, False
        )
        b = com_call(doc, "GetBodies2", 0, True)[0]
        box = [v / MM for v in com_call(b, "GetBodyBox")]
        zc = 0.5 * (box[2] + box[5])
        boss_off = (1 if zc > 0 else -1) * fz
        boss_dir = boss_off if abs(zc) > 10.0 else -boss_off

        com_call(sw, "CloseDoc", com_call(doc, "GetTitle"))
        doc = com_call(sw, "NewDocument", tpl_part, 0, 0.0, 0.0)
        front, top, right = get_default_planes(doc)
        skm, _ = start_sketch_on_plane(doc, front)
        sk_rounded_rect_xy(skm, -5.0, -5.0, 5.0, 5.0, 0.0)
        finish_sketch(skm)
        com_call(
            doc.FeatureManager, "FeatureExtrusion2",
            True, False, False, 6, 0, 20.0 * MM, 0.0,
            False, False, False, False, 0.0, 0.0,
            False, False, False, False, True, True, True,
            0, 0.0, False
        )
        skm, _ = start_sketch_on_plane(doc, front)
        sk_rounded_rect_xy(skm, -6.0, -6.0, 6.0, 6.0, 0.0)
        finish_sketch(skm)
        com_call(
            doc.FeatureManager, "FeatureCut3",
            True, False, False, 6, 0, 12.0 * MM, 0.0,
            False, False, False, False, 0.0, 0.0,
            False, False, False, False, False, True, True,
            True, True, False, 3, 6.0 * MM, False
        )
        b = com_call(doc, "GetBodies2", 0, True)[0]
        box = [v / MM for v in com_call(b, "GetBodyBox")]
        cut_off = (1 if box[5] < 2.0 else -1) * fz

        signs = {"fz": fz, "ty": ty, "rx": rx, "boss_dir": boss_dir, "boss_off": boss_off, "cut_off": cut_off}
        logger.log(f"[Calibrated signs] {signs}")
        return signs
    finally:
        try:
            com_call(sw, "CloseDoc", com_call(doc, "GetTitle"))
        except Exception:
            pass


def extrude_cut_bounded(doc, a_mm: float, b_mm: float, name: str, normal_sign: int, cut_off_sign: int):
    d_mm = abs(b_mm - a_mm)
    mid_n = 0.5 * (a_mm + b_mm) * normal_sign
    t0 = 0 if abs(mid_n) < 1e-6 else 3
    flip_start = (mid_n * cut_off_sign) < 0
    feat = com_call(
        doc.FeatureManager, "FeatureCut3",
        True, False, False, 6, 0, d_mm * MM, 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False, False, True, True,
        True, True, False, t0, abs(mid_n) * MM, flip_start
    )
    if feat is None:
        raise RuntimeError(f"FeatureCut3 failed for {name}")
    feat.Name = name
    return feat


def extrude_boss_bounded(doc, a_mm: float, b_mm: float, name: str, normal_sign: int, boss_dir_sign: int, boss_off_sign: int, merge: bool = True):
    d_mm = abs(b_mm - a_mm)
    start_n = a_mm * normal_sign
    dir_n = (b_mm - a_mm) * normal_sign
    dir_flip = (dir_n * boss_dir_sign) < 0
    t0 = 0 if abs(start_n) < 1e-6 else 3
    flip_start = (start_n * boss_off_sign) < 0
    feat = com_call(
        doc.FeatureManager, "FeatureExtrusion2",
        True, False, dir_flip, 0, 0, d_mm * MM, 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False, merge, True, True,
        t0, abs(start_n) * MM, flip_start
    )
    if feat is None:
        raise RuntimeError(f"FeatureExtrusion2 failed for {name}")
    feat.Name = name
    return feat


def hide_ref_geom(doc):
    feat = com_call(doc, "FirstFeature")
    while feat is not None:
        tn = com_call(feat, "GetTypeName2")
        if tn in ("RefPlane", "OriginProfileFeature", "RefAxis", "CoordSys", "RefSurface", "ProfileFeature"):
            try:
                com_call(doc, "ClearSelection2", True)
                if com_call(feat, "Select2", False, 0):
                    com_call(doc, "BlankRefGeom")
            except Exception:
                pass
        feat = com_call(feat, "GetNextFeature")
    com_call(doc, "ClearSelection2", True)


def save_preview(doc, stem: str, view_id: int):
    hide_ref_geom(doc)
    bmp = OUT / f"{stem}.bmp"
    png = OUT / f"{stem}.png"
    com_call(doc, "ShowNamedView2", "", view_id)
    com_call(doc, "ViewZoomtofit2")
    com_call(doc, "SaveBMP", str(bmp), 1280, 960)
    try:
        from PIL import Image
        with Image.open(bmp) as im:
            im.save(png, format="PNG", optimize=True)
        bmp.unlink(missing_ok=True)
    except Exception:
        pass


def set_color(doc, r: float, g: float, b: float):
    doc.MaterialPropertyValues = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [r, g, b, 0.45, 0.75, 0.35, 0.30, 0.0, 0.0])


def log_summary(doc, label: str, logger: Logger):
    com_call(doc, "ForceRebuild3", False)
    bodies = com_call(doc, "GetBodies2", 0, True)
    if not bodies:
        raise RuntimeError(f"{label}: NO SOLID BODIES!")
    if not isinstance(bodies, (list, tuple)):
        bodies = [bodies]
    sheets = com_call(doc, "GetBodies2", 1, False)
    scnt = len(sheets) if isinstance(sheets, (list, tuple)) else (1 if sheets else 0)
    logger.log(f"[{label}] solid bodies = {len(bodies)}, sheet bodies = {scnt}")
    for i, b in enumerate(bodies):
        bx = [v / MM for v in com_call(b, "GetBodyBox")]
        mp = com_call(b, "GetMassProperties", 1.0)
        vol = mp[3] * 1e6 if mp else 0.0
        logger.log(f"  body {i}: X=[{bx[0]:.2f},{bx[3]:.2f}] Y=[{bx[1]:.2f},{bx[4]:.2f}] Z=[{bx[2]:.2f},{bx[5]:.2f}] size=({bx[3]-bx[0]:.2f}x{bx[4]-bx[1]:.2f}x{bx[5]-bx[2]:.2f}) mm vol={vol:.3f} cm3")


def save_doc(doc, path: Path, logger: Logger):
    err = com_call(doc, "SaveAs3", str(path), 0, 1)
    if err != 0 or not path.exists():
        null_disp = VARIANT(pythoncom.VT_DISPATCH, None)
        errs = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        warns = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        ok = com_call(doc.Extension, "SaveAs3", str(path), 0, 1, null_disp, null_disp, errs, warns)
        if not ok or not path.exists():
            raise RuntimeError(f"SaveAs3 failed for {path} (err={err}, ext_err={errs.value})")
    logger.log(f"  Saved: {path.name} ({path.stat().st_size:,} bytes)")


def close_stale(sw, names: list[str], logger: Logger):
    for n in names:
        try:
            com_call(sw, "CloseDoc", n)
        except Exception:
            pass
    try:
        d = com_call(sw, "GetFirstDocument")
        to_close = []
        while d is not None:
            try:
                pn = com_call(d, "GetPathName") or ""
                tl = com_call(d, "GetTitle") or ""
                if str(OUT).lower() in pn.lower() or "toolfree" in tl.lower():
                    to_close.append(tl)
            except Exception:
                pass
            d = com_call(d, "GetNext")
        for t in to_close:
            logger.log(f"  Closing stale open doc: {t}")
            com_call(sw, "CloseDoc", t)
    except Exception:
        pass


def build_front_toolfree(sw, signs: dict[str, int], logger: Logger) -> tuple[Path, Path]:
    logger.log("\n=== Building DM-MC02_Front_ToolFree.SLDPRT ===")
    src = OFFICIAL / "front_shell_official.sldprt"
    dst = OUT / "DM-MC02_Front_ToolFree.SLDPRT"
    errs = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    doc = com_call(sw, "OpenDoc6", str(src), 1, 1 | 2, "", errs, warns)
    if doc is None:
        raise RuntimeError(f"Failed to open {src}")

    front, top, right = get_default_planes(doc)
    fz = get_plane_normal_axis_sign(sw, doc, front, 2)
    ty = get_plane_normal_axis_sign(sw, doc, top, 1)
    rx = get_plane_normal_axis_sign(sw, doc, right, 0)
    bd, bo, co = signs["boss_dir"], signs["boss_off"], signs["cut_off"]

    # 0. Fill official 0.5 mm engraved text flush
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, 0.80, -19.80, 19.70, 19.80, 0.50)
    finish_sketch(skm)
    extrude_boss_bounded(doc, -0.55, 0.00, "Mod_Fill_Official_Engraving", fz, bd, bo, merge=True)

    # 1..9. All verified v4 functional cutouts
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, 1.40, -7.40, 16.80, 7.40, 1.50)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_MCU_Heatsink_Window", fz, co)

    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, -6.30, -5.85, -0.40, 6.05, 0.70)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_IO_Header_2x12_Window", fz, co)

    skm, _ = start_sketch_on_plane(doc, front)
    sk_circle_xy(skm, 20.30, -2.10, 1.70)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_WS2812_LED_Window", fz, co)

    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, 2.20, 9.20, 5.40, 13.60, 1.00)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_BOOT0_Access", fz, co)

    skm, _ = start_sketch_on_plane(doc, front)
    for yc in (-10.70, -12.30, -13.90):
        sk_rounded_rect_xy(skm, 10.60, yc - 0.45, 15.60, yc + 0.45, 0.44)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_Buzzer_Vent_Slots", fz, co)

    # Widen UART7 & CAN3+UART10 without breaking into P7/P8 power cutouts (P12/P13 upper housing X >= -12.09; official left edge -12.30)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, -12.30, 6.20, -7.10, 15.60, 0.70)
    sk_rounded_rect_xy(skm, -12.30, -15.60, -1.60, -6.60, 0.70)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_Widen_GH125_TopSlots", fz, co)

    # USB-C/RS485 open side: actual J1 body at Y>14 starts at X=-7.32, so X=-8.00 gives 0.68 mm plug margin & 0.20 mm clearance to R=2.00 pillar!
    skm, sk = start_sketch_on_plane(doc, top)
    sk_poly_world(sw, skm, sk, [(-8.00, 0.0, -5.80), (23.50, 0.0, -5.80), (23.50, 0.0, -1.00), (-8.00, 0.0, -1.00)])
    finish_sketch(skm)
    extrude_cut_bounded(doc, 19.60, 22.30, "Mod_USBC_RS485_OpenSide", ty, co)

    # Widen CAN1/CAN2 upward & outward (P2/P3 Y=±[6.93, 12.67]) while preserving sturdy 1.25-1.35 mm ribs beside XT30 (Y=±5.30/±5.20)!
    skm, sk = start_sketch_on_plane(doc, right)
    sk_poly_world(sw, skm, sk, [(0.0, 6.55, -5.80), (0.0, 13.40, -5.80), (0.0, 13.40, -1.00), (0.0, 6.55, -1.00)])
    sk_poly_world(sw, skm, sk, [(0.0, -13.40, -5.80), (0.0, -6.55, -5.80), (0.0, -6.55, -1.00), (0.0, -13.40, -1.00)])
    finish_sketch(skm)
    extrude_cut_bounded(doc, -30.30, -27.70, "Mod_Widen_CAN1_CAN2", rx, co)

    # +X PWM/SBUS full edge relief (P11 reaches Y=13.98, P6 reaches Y=1.13 -> Y=[0.85, 14.55] gives ~0.3-0.57 mm margin)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, 20.05, 0.85, 30.20, 14.55, 0.50)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -5.80, 0.50, "Mod_SBUS_PWM_EdgeRelief", fz, co)

    # +X U13 (12-pin white horizontal header) reaches Z_asm=4.40 mm while official +X wall lip hung down to Z_asm=4.00 (Z_front=-1.50)!
    # Raise +X U13 opening ceiling to Z_front=-1.00 (Z_asm=4.50, flush with inner ceiling) so plugs slide in cleanly with zero rubbing.
    skm, sk = start_sketch_on_plane(doc, right)
    sk_poly_world(sw, skm, sk, [(0.0, -15.50, -5.80), (0.0, 1.00, -5.80), (0.0, 1.00, -1.00), (0.0, -15.50, -1.00)])
    finish_sketch(skm)
    extrude_cut_bounded(doc, 27.70, 30.30, "Mod_Raise_PlusX_U13_Opening", rx, co)
    logger.log("  All 10 functional cutouts OK")

    # 10. Plug the 4 top screw holes & add 4 SYMMETRICAL internal PCB hold-down pillars (Z_front = -5.45 .. 0.00 -> Z_asm = +0.05 .. +5.50)
    #     Exact vertex radial audit verified ALL 4 holes have >= 2.49 mm radial clearance to every real top-side component
    #     (J1 USB-C near (-10.2, +18.0) is actually 2.89 mm away!).
    #     All 4 corners use identical R=2.00 mm (Ø4.00 mm, matching Back standoffs) with R=1.05 mm socket bore (0.95 mm wall).
    skm, _ = start_sketch_on_plane(doc, front)
    for hx, hy in [(-10.20, -18.00), (-10.20, 18.00), (25.80, -18.00), (25.80, 18.00)]:
        sk_circle_xy(skm, hx, hy, 1.35)
    finish_sketch(skm)
    extrude_boss_bounded(doc, -1.00, 0.00, "TF_Plug_Top_ScrewHoles", fz, bd, bo, merge=True)

    skm, _ = start_sketch_on_plane(doc, front)
    for hx, hy in [(-10.20, -18.00), (-10.20, 18.00), (25.80, -18.00), (25.80, 18.00)]:
        sk_circle_xy(skm, hx, hy, 2.00)
    finish_sketch(skm)
    extrude_boss_bounded(doc, -5.45, -0.95, "TF_PCB_HoldDown_Pillars", fz, bd, bo, merge=True)

    # 4-Point symmetrical alignment sockets (R=1.05 mm, depth 1.30 mm -> Z_asm = +0.05..+1.35; Back pin tip reaches +0.85, 0.50 mm gap!)
    skm, _ = start_sketch_on_plane(doc, front)
    for hx, hy in [(-10.20, -18.00), (-10.20, 18.00), (25.80, -18.00), (25.80, 18.00)]:
        sk_circle_xy(skm, hx, hy, 1.05)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -5.60, -4.15, "TF_Alignment_Sockets_4Pt", fz, co)
    logger.log("  [TF] Plugged 4 holes + 4 symmetrical R=2.00 pillars + 4-point alignment sockets OK")

    # 11. 4 Outward 45-deg Chamfered Catch Lugs on +Y / -Y outer faces (ZERO wall weakening, 100% support-free!)
    #     In assembly: Z_asm = +1.70..+3.40 -> in front frame: Z_front = -3.80..-2.10!
    #     Protrudes 0.50 mm outward (Y = ±21.70 -> ±22.20), slight 0.05 mm overlap into wall for clean manifold merge.
    for idx, (x1, x2) in enumerate(SNAP_X_RANGES, start=1):
        for s_name, sy in (("PlusY", 1), ("MinusY", -1)):
            skm, sk = start_sketch_on_plane(doc, right)
            y_in = sy * 21.65
            y_pk = sy * 22.20
            sk_poly_world(sw, skm, sk, [
                (0.0, y_in, -3.80),  # Z_asm = +1.70 (lower entry slope starts)
                (0.0, y_pk, -3.30),  # Z_asm = +2.20 (45 deg)
                (0.0, y_pk, -2.60),  # Z_asm = +2.90 (0.70 mm flat plateau)
                (0.0, y_in, -2.10),  # Z_asm = +3.40 (45 deg locking slope, support-free upside down!)
            ])
            finish_sketch(skm)
            extrude_boss_bounded(doc, x1, x2, f"TF_CatchLug_{s_name}_{idx}", rx, bd, bo, merge=True)
    logger.log("  [TF] Added 4 chamfered outward catch lugs OK")

    set_color(doc, 0.24, 0.27, 0.32)
    log_summary(doc, "DM-MC02_Front_ToolFree", logger)
    save_doc(doc, dst, logger)
    stl = OUT / "DM-MC02_Front_ToolFree.STL"
    save_doc(doc, stl, logger)

    save_preview(doc, "preview_front_iso", 7)
    save_preview(doc, "preview_front_top", 1)
    save_preview(doc, "preview_front_inside", 2)
    save_preview(doc, "preview_front_minusX", 3)
    save_preview(doc, "preview_front_plusX", 4)
    com_call(sw, "CloseDoc", com_call(doc, "GetTitle"))
    return dst, stl


def build_back_toolfree(sw, signs: dict[str, int], logger: Logger) -> tuple[Path, Path]:
    logger.log("\n=== Building DM-MC02_Back_ToolFree.SLDPRT ===")
    src = OFFICIAL / "back_shell_official.sldprt"
    dst = OUT / "DM-MC02_Back_ToolFree.SLDPRT"
    errs = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    doc = com_call(sw, "OpenDoc6", str(src), 1, 1 | 2, "", errs, warns)
    if doc is None:
        raise RuntimeError(f"Failed to open {src}")

    # Permanently DELETE stray Surface-Imported1 (43-face closed ghost shell!)
    feat = com_call(doc, "FirstFeature")
    while feat is not None:
        nxt = com_call(feat, "GetNextFeature")
        if com_call(feat, "GetTypeName2") == "RefSurface":
            fname = feat.Name
            com_call(doc, "ClearSelection2", True)
            if com_call(feat, "Select2", False, 0):
                ok_del = com_call(doc.Extension, "DeleteSelection2", 1)
                logger.log(f"  Deleted stray surface feature '{fname}': ok={ok_del}")
        feat = nxt
    com_call(doc, "ClearSelection2", True)

    front, _, right = get_default_planes(doc)
    fz = get_plane_normal_axis_sign(sw, doc, front, 2)
    rx = get_plane_normal_axis_sign(sw, doc, right, 0)
    bd, bo, co = signs["boss_dir"], signs["boss_off"], signs["cut_off"]

    # 1. Floor reinforcement +0.60 mm outward (NO holes cut -> clean sealed bottom plate!)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, -29.70, -21.70, 29.70, 21.70, 2.00)
    finish_sketch(skm)
    extrude_boss_bounded(doc, 0.00, 0.60, "Mod_Floor_Reinforce_0.6mm", fz, bd, bo, merge=True)

    # 2. Plug the 4 existing Ø2.50 mm screw holes solidly (Z_back = -4.20 .. +0.05)
    skm, _ = start_sketch_on_plane(doc, front)
    for hx, hy in [(-25.80, -18.00), (-25.80, 18.00), (10.20, -18.00), (10.20, 18.00)]:
        sk_circle_xy(skm, hx, hy, 1.35)
    finish_sketch(skm)
    extrude_boss_bounded(doc, -4.20, 0.05, "TF_Plug_Back_ScrewHoles", fz, bd, bo, merge=True)

    # 3. 4 SYMMETRICAL Stepped PCB Locating Pegs & Shell-Locking Alignment Pins rising from standoff tops (Z_back = -4.20)
    #    Base Ø2.10 mm (R=1.05, Z_back=-5.60..-4.15 -> sits snugly in all 4 Ø2.40 PCB holes!)
    #    Extended 4-Point Shell-Locking Alignment Pins on ALL 4 corners:
    #      R=0.85 mm (Ø1.70 mm), Z_back = -6.85..-5.55 -> reaches Z_asm = +0.85 mm, engaging all 4 Front R=1.05 sockets by 0.80 mm!
    skm, _ = start_sketch_on_plane(doc, front)
    for hx, hy in [(-25.80, -18.00), (-25.80, 18.00), (10.20, -18.00), (10.20, 18.00)]:
        sk_circle_xy(skm, hx, hy, 1.05)
    finish_sketch(skm)
    extrude_boss_bounded(doc, -5.60, -4.15, "TF_PCB_LocatingPegs_Base", fz, bd, bo, merge=True)

    skm, _ = start_sketch_on_plane(doc, front)
    for hx, hy in [(-25.80, -18.00), (-25.80, 18.00), (10.20, -18.00), (10.20, 18.00)]:
        sk_circle_xy(skm, hx, hy, 0.85)
    finish_sketch(skm)
    extrude_boss_bounded(doc, -6.85, -5.55, "TF_Shell_AlignmentPins_4Pt", fz, bd, bo, merge=True)
    logger.log("  [TF] Plugged back holes + 4 symmetrical PCB locating pegs + 4-point alignment pins OK")

    # 3b. Shallow 0.35 mm inner floor relief pocket under tall rear inductor L3
    #     Audit found L3 reaches Z_asm=-4.91 mm vs inner floor -5.00 mm (only 0.09 mm margin!).
    #     L3 X_asm=[-6.43,+0.57] -> X_back=[-0.57,+6.43], Y_back=[+4.32,+10.92]. Relief gives 0.44 mm clearance, keeps 1.25 mm solid floor!
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, -1.20, 3.70, 7.10, 11.60, 1.00)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.10, -0.65, "Mod_L3_Inductor_Relief", fz, co)
    logger.log("  [Audit Fix] Added 0.35 mm inner floor relief under tall rear inductor L3 OK")

    # 4. Rear MCU & Buck-Inductor Cooling Vents (5 narrow slots)
    skm, _ = start_sketch_on_plane(doc, front)
    for xc in (-15.00, -12.00, -9.00, -6.00, -3.00):
        sk_rounded_rect_xy(skm, xc - 0.80, -6.20, xc + 0.80, 6.20, 0.78)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 1.00, "Mod_Rear_MCU_Vents", fz, co)

    # 5. Rear 24-pin DCMI FPC1 Ribbon Slot (same verified v4 opening)
    skm, sk = start_sketch_on_plane(doc, right)
    sk_poly_world(sw, skm, sk, [(0.0, -15.00, -6.20), (0.0, 0.20, -6.20), (0.0, 0.20, -2.00), (0.0, -15.00, -2.00)])
    finish_sketch(skm)
    extrude_cut_bounded(doc, -30.30, -27.95, "Mod_FPC1_DCMI_Slot", rx, co)

    # 6. 4 External Flexible Cantilever Snap Latches on +Y / -Y walls (100% 45-deg support-free + root stress relief!)
    #    Audit upgrades:
    #      - 45-deg root gusset chamfer (Z_back -1.20..-1.85) eliminates sharp 90-deg stress concentration!
    #      - True 45-deg fingertip release lip (Z_back -9.80..-10.25, 0.45 over 0.45) prints razor-clean with zero droop!
    for idx, (xa1, xa2) in enumerate(SNAP_X_RANGES, start=1):
        xb1, xb2 = -xa2, -xa1
        for s_name, sy in (("PlusY", 1), ("MinusY", -1)):
            skm, sk = start_sketch_on_plane(doc, right)
            pts = [
                (0.0, sy * 21.65,   0.60),  # root inner-bottom (flush with reinforced bed face!)
                (0.0, sy * 23.55,   0.60),  # root outer-bottom
                (0.0, sy * 23.55,  -9.80),  # outer wall up to 45-deg thumb lip
                (0.0, sy * 24.00, -10.25),  # true 45-deg fingertip release lip (zero droop!)
                (0.0, sy * 24.00, -10.49),  # lip flat top
                (0.0, sy * 22.35, -10.49),  # arm top inner
                (0.0, sy * 21.78,  -9.92),  # barb upper entry ramp (45 deg)
                (0.0, sy * 21.78,  -9.52),  # barb 0.40 mm flat tip
                (0.0, sy * 22.35,  -8.95),  # barb lower locking wedge (45 deg, support-free!)
                (0.0, sy * 22.35,  -1.85),  # arm inner face down to 45-deg root stress-relief gusset
                (0.0, sy * 21.65,  -1.15),  # 45-deg root stress-relief slope (eliminates sharp corner!)
            ]
            sk_poly_world(sw, skm, sk, pts)
            finish_sketch(skm)
            extrude_boss_bounded(doc, xb1, xb2, f"TF_SnapArm_{s_name}_{idx}", rx, bd, bo, merge=True)
    logger.log("  [TF] Added 4 root-filleted 45-deg support-free snap arms OK")

    set_color(doc, 0.28, 0.31, 0.37)
    log_summary(doc, "DM-MC02_Back_ToolFree", logger)
    save_doc(doc, dst, logger)
    stl = OUT / "DM-MC02_Back_ToolFree.STL"
    save_doc(doc, stl, logger)

    save_preview(doc, "preview_back_iso", 7)
    save_preview(doc, "preview_back_outer", 1)
    save_preview(doc, "preview_back_inside", 2)
    save_preview(doc, "preview_back_minusX", 3)
    save_preview(doc, "preview_back_plusY", 5)
    com_call(sw, "CloseDoc", com_call(doc, "GetTitle"))
    return dst, stl


def build_assembly(sw, tpl_asm: str, front_p: Path, back_p: Path, logger: Logger) -> Path:
    logger.log("\n=== Building DM-MC02_Assembly_ToolFree.SLDASM ===")
    errs = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    df = com_call(sw, "OpenDoc6", str(front_p), 1, 1, "", errs, warns)
    db = com_call(sw, "OpenDoc6", str(back_p), 1, 1, "", errs, warns)

    asm = com_call(sw, "NewDocument", tpl_asm, 0, 0.0, 0.0)
    mu = com_call(sw, "GetMathUtility")
    tf_front = com_call(mu, "CreateTransform", VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_R8,
        [1, 0, 0,  0, 1, 0,  0, 0, 1,  0.0, 0.0, 5.50 * MM,  1.0,  0, 0, 0]
    ))
    tf_back = com_call(mu, "CreateTransform", VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_R8,
        [-1, 0, 0,  0, 1, 0,  0, 0, -1,  0.0, 0.0, -6.00 * MM,  1.0,  0, 0, 0]
    ))

    cf = com_call(asm, "AddComponent5", str(front_p), 0, "", False, "", 0.0, 0.0, 0.0)
    cb = com_call(asm, "AddComponent5", str(back_p), 0, "", False, "", 0.0, 0.0, 0.0)
    cf.Transform2 = tf_front
    cb.Transform2 = tf_back

    for c in (cf, cb):
        com_call(asm, "ClearSelection2", True)
        com_call(c, "Select2", False, 0)
        com_call(asm, "FixComponent")
    com_call(asm, "ClearSelection2", True)
    com_call(asm, "ForceRebuild3", False)

    bx = [v / MM for v in com_call(asm, "GetBox", 0)]
    logger.log(
        f"  Assembly bbox: X=[{bx[0]:.2f},{bx[3]:.2f}] Y=[{bx[1]:.2f},{bx[4]:.2f}] Z=[{bx[2]:.2f},{bx[5]:.2f}] "
        f"size=({bx[3]-bx[0]:.2f} x {bx[4]-bx[1]:.2f} x {bx[5]-bx[2]:.2f}) mm"
    )

    try:
        idm = asm.InterferenceDetectionManager
        idm.TreatCoincidenceAsInterference = False
        idm.IncludeMultibodyPartInterferences = False
        intfs = com_call(idm, "GetInterferences")
        cnt = com_call(idm, "GetInterferenceCount")
        logger.log(f"  [Interference Detection] count = {cnt}")
        if intfs:
            for idx, itf in enumerate(intfs):
                vol = itf.Volume * 1e9
                cnames = [x.Name2 for x in itf.Components] if itf.Components else []
                logger.log(f"    interference #{idx+1}: {vol:.3f} mm3 between {cnames}")
        com_call(idm, "Done")
    except Exception as e:
        logger.log(f"  [WARN] InterferenceDetection error: {e}")

    asm_path = OUT / "DM-MC02_Assembly_ToolFree.SLDASM"
    save_doc(asm, asm_path, logger)
    save_doc(asm, OUT / "DM-MC02_Assembly_ToolFree.STEP", logger)

    save_preview(asm, "preview_asm_iso", 7)
    save_preview(asm, "preview_asm_front", 1)
    save_preview(asm, "preview_asm_back", 2)
    save_preview(asm, "preview_asm_minusX", 3)
    save_preview(asm, "preview_asm_plusX", 4)
    save_preview(asm, "preview_asm_plusY", 5)

    com_call(sw, "CloseDoc", com_call(asm, "GetTitle"))
    for d in (df, db):
        if d is not None:
            try:
                com_call(sw, "CloseDoc", com_call(d, "GetTitle"))
            except Exception:
                pass
    return asm_path


def main():
    logger = Logger(LOG_PATH)
    try:
        sw = connect_sw(logger)
        close_stale(sw, [
            "front_shell_official.sldprt", "front_shell_official",
            "back_shell_official.sldprt", "back_shell_official",
            "DM-MC02_Assembly_ToolFree.SLDASM", "DM-MC02_Assembly_ToolFree",
            "DM-MC02_Front_ToolFree.SLDPRT", "DM-MC02_Front_ToolFree",
            "DM-MC02_Back_ToolFree.SLDPRT", "DM-MC02_Back_ToolFree",
        ], logger)
        tpl_part = resolve_template(sw, 8, TEMPLATE_PART)
        tpl_asm = resolve_template(sw, 9, TEMPLATE_ASM)
        signs = calibrate_sw_signs(sw, tpl_part, logger)
        fp, _ = build_front_toolfree(sw, signs, logger)
        bp, _ = build_back_toolfree(sw, signs, logger)
        build_assembly(sw, tpl_asm, fp, bp, logger)
        logger.log("\n=== ALL DONE SUCCESSFULLY ===")
    except Exception:
        logger.log("\n=== BUILD FAILED ===")
        logger.log(traceback.format_exc())
        sys.exit(1)
    finally:
        logger.close()


if __name__ == "__main__":
    main()
