# -*- coding: utf-8 -*-
"""
Modify official Damiao DM-MC02 (H723) SolidWorks shells in-place (on copies!)
using SolidWorks 2026 COM automation.

Preserves original official files under ./official/ and generates:
  ./modified/DM-MC02_Front_Mod.SLDPRT   (native editable feature tree)
  ./modified/DM-MC02_Back_Mod.SLDPRT    (native editable feature tree)
  ./modified/DM-MC02_Assembly_Mod.SLDASM
  ./modified/DM-MC02_Front_Mod.STL      (fine binary mm STL, ready to slice)
  ./modified/DM-MC02_Back_Mod.STL       (fine binary mm STL, ready to slice)
  ./modified/DM-MC02_Assembly_Mod.STEP
  ./modified/preview_*.png              (clean plane-hidden renders)
"""

from __future__ import annotations

import math
import os
import shutil
import sys
import traceback
from pathlib import Path

import pythoncom
import win32com.client
from win32com.client import VARIANT

MM = 0.001

ROOT = Path(__file__).resolve().parent.parent
OFFICIAL = ROOT / "official"
OUT = ROOT / "build_out" / "screwed"
OUT.mkdir(parents=True, exist_ok=True)
LOG_PATH = OUT / "build_log.txt"

TEMPLATE_PART = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2026\templates\gb_part.prtdot"
TEMPLATE_ASM = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2026\templates\gb_assembly.asmdot"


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
    com_call(sw, "SetUserPreferenceToggle", 10, False)     # swInputDimValOnCreate
    com_call(sw, "SetUserPreferenceIntegerValue", 211, 0)  # swExportStlUnits = mm
    com_call(sw, "SetUserPreferenceToggle", 69, True)      # swSTLBinaryFormat
    com_call(sw, "SetUserPreferenceToggle", 70, False)     # swSTLShowInfoOnSave
    com_call(sw, "SetUserPreferenceToggle", 71, True)      # swSTLDontTranslateToPositive
    com_call(sw, "SetUserPreferenceIntegerValue", 78, 2)   # swSTLQuality_Fine
    return sw


def resolve_template(sw, pref_id: int, fallback: str) -> str:
    tpl = com_call(sw, "GetUserPreferenceStringValue", pref_id)
    if tpl and os.path.isfile(tpl):
        return tpl
    if os.path.isfile(fallback):
        return fallback
    raise FileNotFoundError(f"Template not found (pref={pref_id}, fallback={fallback})")


def get_default_planes(doc):
    """Return [Front(XY), Top(XZ), Right(YZ)] RefPlane IFeature objects."""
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


def sk_line_w(sw, skm, sketch, x1, y1, z1, x2, y2, z2):
    p1 = world_to_sketch(sw, sketch, x1, y1, z1)
    p2 = world_to_sketch(sw, sketch, x2, y2, z2)
    com_call(skm, "CreateLine", p1[0], p1[1], 0.0, p2[0], p2[1], 0.0)


def sk_rect_world(sw, skm, sketch, pts3d: list[tuple[float, float, float]]):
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
    """MidPlane bounded cut along active sketch plane normal (symmetric -> impossible to flip direction!)."""
    d_mm = abs(b_mm - a_mm)
    mid_mm = 0.5 * (a_mm + b_mm)
    mid_n = mid_mm * normal_sign
    t0 = 0 if abs(mid_n) < 1e-6 else 3
    flip_start = (mid_n * cut_off_sign) < 0
    feat = com_call(
        doc.FeatureManager, "FeatureCut3",
        True, False, False,
        6, 0, d_mm * MM, 0.0,  # swEndCondMidPlane = 6
        False, False, False, False, 0.0, 0.0,
        False, False, False, False,
        False, True, True,
        True, True, False,
        t0, abs(mid_n) * MM, flip_start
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
        True, False, dir_flip,
        0, 0, d_mm * MM, 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False,
        merge, True, True,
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
    mat = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [r, g, b, 0.45, 0.75, 0.35, 0.30, 0.0, 0.0])
    doc.MaterialPropertyValues = mat


def log_summary(doc, label: str, logger: Logger):
    com_call(doc, "ForceRebuild3", False)
    bodies = com_call(doc, "GetBodies2", 0, True)
    if not bodies:
        raise RuntimeError(f"{label}: NO SOLID BODIES!")
    if not isinstance(bodies, (list, tuple)):
        bodies = [bodies]
    logger.log(f"[{label}] solid bodies = {len(bodies)}")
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


def close_stale(sw, names: list[str], logger: Logger | None = None):
    for n in names:
        try:
            com_call(sw, "CloseDoc", n)
        except Exception:
            pass
    # Also sweep any open doc inside our scratch OUT directory
    try:
        d = com_call(sw, "GetFirstDocument")
        to_close = []
        while d is not None:
            try:
                pn = com_call(d, "GetPathName") or ""
                if str(OUT).lower() in pn.lower():
                    to_close.append(com_call(d, "GetTitle"))
            except Exception:
                pass
            d = com_call(d, "GetNext")
        for t in to_close:
            if logger:
                logger.log(f"  Closing stale open doc: {t}")
            com_call(sw, "CloseDoc", t)
    except Exception:
        pass


def build_front_mod(sw, signs: dict[str, int], logger: Logger) -> tuple[Path, Path]:
    logger.log("\n=== Building DM-MC02_Front_Mod.SLDPRT ===")
    src = OFFICIAL / "front_shell_official.sldprt"
    dst = OUT / "DM-MC02_Front_Mod.SLDPRT"
    errs = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    doc = com_call(sw, "OpenDoc6", str(src), 1, 1 | 2, "", errs, warns)  # Silent + ReadOnly!
    if doc is None:
        raise RuntimeError(f"Failed to open {src}")
    logger.log(f"  Opened {src.name} ReadOnly (errs={errs.value}, warns={warns.value})")
    # Ensure exact coordinate signs on imported doc too
    front, top, right = get_default_planes(doc)
    fz = get_plane_normal_axis_sign(sw, doc, front, 2)
    ty = get_plane_normal_axis_sign(sw, doc, top, 1)
    rx = get_plane_normal_axis_sign(sw, doc, right, 0)
    co = signs["cut_off"]

    # 0. Fill in the official 0.50 mm deep engraved "达妙科技" text so the top plate is 100% factory-flat
    #    and full 1.00 mm thick (eliminates jagged half-cut letter fragments around MCU/BOOT0/Buzzer!).
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, 0.80, -19.80, 19.70, 19.80, 0.50)
    finish_sketch(skm)
    extrude_boss_bounded(doc, -0.55, 0.00, "Mod_Fill_Official_Engraving", fz, signs["boss_dir"], signs["boss_off"], merge=True)
    logger.log("  [0/9] Filled official engraved text flush at Z=0.00 OK")

    # 1. MCU Heatsink Window (STM32H723VGT6, 15.4 x 14.8 mm, fits 14x14 / 15x15 heatsink!)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, 1.40, -7.40, 16.80, 7.40, 1.50)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_MCU_Heatsink_Window", fz, co)
    logger.log("  [1/9] MCU heatsink window OK")

    # 2. 2x12 IO Expansion Header Window (5.9 x 11.2 mm; leaves 1.80 mm bridge to MCU, 1.20 mm to CAN3/UART10)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, -6.30, -5.40, -0.40, 5.80, 0.80)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_IO_Header_2x12_Window", fz, co)
    logger.log("  [2/9] IO 2x12 window OK")

    # 3. WS2812 RGB LED Status Window (Ø3.6 mm -> leaves 1.30 mm bridge to PWM/SBUS opening at Y=0.90)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_circle_xy(skm, 20.30, -2.10, 1.70)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_WS2812_LED_Window", fz, co)
    logger.log("  [3/9] WS2812 LED window OK")

    # 4. BOOT0 DFU Pads Access Slot (3.2 x 4.4 mm rounded slot)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, 2.20, 9.20, 5.40, 13.60, 1.00)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_BOOT0_Access", fz, co)
    logger.log("  [4/9] BOOT0 access OK")

    # 5. Buzzer Sound Grille & Convection Vents (3 narrow slots over BUZZER1)
    skm, _ = start_sketch_on_plane(doc, front)
    for yc in (-10.70, -12.30, -13.90):
        sk_rounded_rect_xy(skm, 10.60, yc - 0.45, 15.60, yc + 0.45, 0.44)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_Buzzer_Vent_Slots", fz, co)
    logger.log("  [5/9] Buzzer vents OK")

    # 6. Widen UART7 & CAN3+UART10 GH1.25 Top Cutouts (easier latch/finger access, keep >=1.15 mm to screw holes)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, -12.30, 6.20, -7.10, 15.60, 0.80)      # UART7 (was -12.30..-7.60 x 6.60..15.40)
    sk_rounded_rect_xy(skm, -12.30, -15.60, -1.60, -6.60, 0.80)    # CAN3+UART10 (was -12.30..-2.10 x -15.40..-6.60)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 0.50, "Mod_Widen_GH125_TopSlots", fz, co)
    logger.log("  [6/9] Widen GH125 top slots OK")

    # 7. +Y Side Wall: Remove fragile 0.75 mm pillar (X=1.75..2.50), widen USB-C (-8.00) & raise top ceiling (-1.00)
    skm, sk = start_sketch_on_plane(doc, top)
    sk_rect_world(sw, skm, sk, [
        (-8.00, 0.0, -5.80),
        (23.50, 0.0, -5.80),
        (23.50, 0.0, -1.00),
        (-8.00, 0.0, -1.00),
    ])
    finish_sketch(skm)
    extrude_cut_bounded(doc, 19.60, 22.30, "Mod_USBC_RS485_OpenSide", ty, co)
    logger.log("  [7/9] +Y USB-C/RS485 open side OK")

    # 8. -X Side Wall: Slightly widen CAN1 / CAN2 GH1.25 openings (+0.5 mm each side)
    skm, sk = start_sketch_on_plane(doc, right)
    sk_rect_world(sw, skm, sk, [
        (0.0, 6.20, -5.80),
        (0.0, 13.50, -5.80),
        (0.0, 13.50, -1.00),
        (0.0, 6.20, -1.00),
    ])
    sk_rect_world(sw, skm, sk, [
        (0.0, -13.50, -5.80),
        (0.0, -6.10, -5.80),
        (0.0, -6.10, -1.00),
        (0.0, -13.50, -1.00),
    ])
    finish_sketch(skm)
    extrude_cut_bounded(doc, -30.30, -27.70, "Mod_Widen_CAN1_CAN2", rx, co)
    logger.log("  [8/9] -X CAN1/CAN2 widen OK")

    # 9. +X Side Wall: Open PWM + SBUS/DBUS edge straight to X=29.70 (eliminates DJI DBUS/servo plug wall collision!)
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, 20.05, 0.90, 30.20, 14.20, 0.50)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -5.80, 0.50, "Mod_SBUS_PWM_EdgeRelief", fz, co)
    logger.log("  [9/9] +X SBUS/PWM edge relief OK")

    set_color(doc, 0.24, 0.27, 0.32)  # Dark slate anodized look
    log_summary(doc, "DM-MC02_Front_Mod", logger)
    save_doc(doc, dst, logger)
    stl = OUT / "DM-MC02_Front_Mod.STL"
    save_doc(doc, stl, logger)

    save_preview(doc, "preview_front_iso", 7)
    save_preview(doc, "preview_front_top", 1)     # Front view = +Z outer face
    save_preview(doc, "preview_front_inside", 2)  # Back view = inner face
    save_preview(doc, "preview_front_plusY", 5)   # Top view = USB-C / RS485 wall
    save_preview(doc, "preview_front_plusX", 4)   # Right view = PWM / SBUS / LCD wall
    save_preview(doc, "preview_front_minusX", 3)  # Left view = XT30 / CAN1 / CAN2 wall

    com_call(sw, "CloseDoc", com_call(doc, "GetTitle"))
    return dst, stl


def build_back_mod(sw, signs: dict[str, int], logger: Logger) -> tuple[Path, Path]:
    logger.log("\n=== Building DM-MC02_Back_Mod.SLDPRT ===")
    src = OFFICIAL / "back_shell_official.sldprt"
    dst = OUT / "DM-MC02_Back_Mod.SLDPRT"
    errs = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    doc = com_call(sw, "OpenDoc6", str(src), 1, 1 | 2, "", errs, warns)  # Silent + ReadOnly!
    if doc is None:
        raise RuntimeError(f"Failed to open {src}")
    logger.log(f"  Opened {dst.name} (errs={errs.value}, warns={warns.value})")

    # Permanently DELETE stray official Surface-Imported1 (43-face closed ghost shell at X[-29.5,29.5] Z[-6,0]
    # that visually blocks FPC1 slot & vents and causes severe Z-fighting in SolidWorks/STEP!).
    feat = com_call(doc, "FirstFeature")
    while feat is not None:
        nxt = com_call(feat, "GetNextFeature")
        if com_call(feat, "GetTypeName2") == "RefSurface":
            fname = feat.Name
            try:
                com_call(doc, "ClearSelection2", True)
                if com_call(feat, "Select2", False, 0):
                    ok_del = com_call(doc.Extension, "DeleteSelection2", 1)  # swDelete_Absorbed = 1
                    logger.log(f"  Deleted stray surface feature '{fname}': ok={ok_del}")
            except Exception as e:
                logger.log(f"  [WARN] DeleteSelection2 failed for {fname}: {e}")
        feat = nxt
    # Verify remaining sheet/surface bodies and delete via InsertDeleteBody if any remain!
    sheets = com_call(doc, "GetBodies2", 1, False)
    if sheets:
        if not isinstance(sheets, (list, tuple)):
            sheets = [sheets]
        com_call(doc, "ClearSelection2", True)
        for sb in sheets:
            com_call(sb, "Select2", True, None)
            sb.Visible = False
        try:
            del_feat = com_call(doc.FeatureManager, "InsertDeleteBody2", False)
            if del_feat is not None:
                del_feat.Name = "Mod_Delete_GhostSurface"
            logger.log(f"  Inserted DeleteBody for {len(sheets)} stray sheet body(ies)")
        except Exception as e:
            logger.log(f"  [WARN] InsertDeleteBody2 fallback ({e}); hid sheet body")
    com_call(doc, "ClearSelection2", True)
    rem_sheets = com_call(doc, "GetBodies2", 1, True)
    rem_cnt = len(rem_sheets) if isinstance(rem_sheets, (list, tuple)) else (1 if rem_sheets else 0)
    logger.log(f"  Visible SheetBodies remaining = {rem_cnt}")

    front, _, right = get_default_planes(doc)
    fz = get_plane_normal_axis_sign(sw, doc, front, 2)
    rx = get_plane_normal_axis_sign(sw, doc, right, 0)
    bd, bo, co = signs["boss_dir"], signs["boss_off"], signs["cut_off"]

    # 1. Optional Floor Reinforcement (+0.60 mm outward -> 1.60 mm total solid floor instead of flimsy 1.00 mm!)
    #    Keeps inner underside component clearance (3.20 mm) 100% untouched!
    skm, _ = start_sketch_on_plane(doc, front)
    sk_rounded_rect_xy(skm, -29.70, -21.70, 29.70, 21.70, 2.00)
    # Cut out the 4 through-holes so mounting holes stay open cleanly
    for hx, hy in [(-25.80, -18.00), (-25.80, 18.00), (10.20, -18.00), (10.20, 18.00)]:
        sk_circle_xy(skm, hx, hy, 1.25)
    finish_sketch(skm)
    extrude_boss_bounded(doc, 0.00, 0.60, "Mod_Floor_Reinforce_0.6mm", fz, bd, bo, merge=True)

    # 2. Rear MCU Cooling Vent Slots (flipped X: front [+1.40, +16.80] -> back [-16.80, -1.40]!)
    #    5 narrow 1.60 mm slots (blocks stray M2.5/M3 screws while enabling bottom-to-top airflow)
    skm, _ = start_sketch_on_plane(doc, front)
    for xc in (-15.00, -12.00, -9.00, -6.00, -3.00):
        sk_rounded_rect_xy(skm, xc - 0.80, -6.20, xc + 0.80, 6.20, 0.78)
    finish_sketch(skm)
    extrude_cut_bounded(doc, -1.50, 1.00, "Mod_Rear_MCU_Vents", fz, co)

    # 3. 24-pin DCMI Camera FPC1 Ribbon Slot (-X_back edge, Y_back in [-15.00, +0.20], open from rim -6.00 to -2.00)
    #    Measured from CtrBoard-H7 STEP: FPC1 = X_b [-27.78,-24.28], Y_b [-14.46,-0.45], height 1.02mm below PCB (-4.20..-3.18).
    #    Opening to rim avoids FDM bridge overhang & lets you install the PCB with ribbon pre-seated; 2.60 mm floor lip stays solid.
    skm, sk = start_sketch_on_plane(doc, right)
    sk_rect_world(sw, skm, sk, [
        (0.0, -15.00, -6.20),
        (0.0,   0.20, -6.20),
        (0.0,   0.20, -2.00),
        (0.0, -15.00, -2.00),
    ])
    finish_sketch(skm)
    extrude_cut_bounded(doc, -30.30, -27.95, "Mod_FPC1_DCMI_Slot", rx, co)
    logger.log("  [3/3] Back FPC1 DCMI ribbon slot OK")

    set_color(doc, 0.28, 0.31, 0.37)
    log_summary(doc, "DM-MC02_Back_Mod", logger)
    save_doc(doc, dst, logger)
    stl = OUT / "DM-MC02_Back_Mod.STL"
    save_doc(doc, stl, logger)

    save_preview(doc, "preview_back_iso", 7)
    save_preview(doc, "preview_back_outer", 1)
    save_preview(doc, "preview_back_inside", 2)
    save_preview(doc, "preview_back_minusX", 3)

    com_call(sw, "CloseDoc", com_call(doc, "GetTitle"))
    return dst, stl


def build_assembly(sw, tpl_asm: str, front_p: Path, back_p: Path, logger: Logger) -> Path:
    logger.log("\n=== Building DM-MC02_Assembly_Mod.SLDASM ===")
    errs = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    warns = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    logger.log("  Opening front & back parts...")
    df = com_call(sw, "OpenDoc6", str(front_p), 1, 1, "", errs, warns)
    db = com_call(sw, "OpenDoc6", str(back_p), 1, 1, "", errs, warns)
    logger.log("  Creating new assembly doc...")
    asm = com_call(sw, "NewDocument", tpl_asm, 0, 0.0, 0.0)
    logger.log("  Assembly created; inserting components...")
    mu = com_call(sw, "GetMathUtility")

    # Front shell: Z = [-5.50, 0.00] -> shift Z by +5.50 mm so split rim sits at Z=0 and outer face at Z=+5.50
    tf_front = com_call(mu, "CreateTransform", VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_R8,
        [1, 0, 0,
         0, 1, 0,
         0, 0, 1,
         0.0, 0.0, 5.50 * MM,
         1.0,
         0, 0, 0]
    ))
    # Back shell: flip 180 deg around Y (x -> -x, z -> -z) and shift Z by -6.00 mm so split rim sits at Z=0 and reinforced floor at Z=-6.60!
    tf_back = com_call(mu, "CreateTransform", VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_R8,
        [-1, 0, 0,
          0, 1, 0,
          0, 0, -1,
          0.0, 0.0, -6.00 * MM,
          1.0,
          0, 0, 0]
    ))

    cf = com_call(asm, "AddComponent5", str(front_p), 0, "", False, "", 0.0, 0.0, 0.0)
    cb = com_call(asm, "AddComponent5", str(back_p), 0, "", False, "", 0.0, 0.0, 0.0)
    cf.Transform2 = tf_front
    cb.Transform2 = tf_back
    logger.log("  Components placed & transformed; fixing...")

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

    # Interference detection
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

    asm_path = OUT / "DM-MC02_Assembly_Mod.SLDASM"
    save_doc(asm, asm_path, logger)
    step_path = OUT / "DM-MC02_Assembly_Mod.STEP"
    try:
        save_doc(asm, step_path, logger)
    except Exception as e:
        logger.log(f"  [WARN] STEP export warn: {e}")

    save_preview(asm, "preview_asm_iso", 7)
    save_preview(asm, "preview_asm_front", 1)
    save_preview(asm, "preview_asm_back", 2)
    save_preview(asm, "preview_asm_plusY", 5)
    save_preview(asm, "preview_asm_plusX", 4)
    save_preview(asm, "preview_asm_minusX", 3)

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
            "DM-MC02_Assembly_Mod.SLDASM", "DM-MC02_Assembly_Mod",
            "DM-MC02_Front_Mod.SLDPRT", "DM-MC02_Front_Mod",
            "DM-MC02_Back_Mod.SLDPRT", "DM-MC02_Back_Mod",
        ], logger)
        tpl_part = resolve_template(sw, 8, TEMPLATE_PART)
        tpl_asm = resolve_template(sw, 9, TEMPLATE_ASM)
        signs = calibrate_sw_signs(sw, tpl_part, logger)
        fp, fstl = build_front_mod(sw, signs, logger)
        bp, bstl = build_back_mod(sw, signs, logger)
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
