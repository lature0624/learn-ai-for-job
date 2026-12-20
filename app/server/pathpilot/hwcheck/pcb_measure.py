# SPDX-License-Identifier: GPL-2.0-or-later（直接調用 gmsh／KiCad，獨立進程運行；見 NOTICE）
"""用途：在 bwrap 沙箱內量測用戶上傳的 KiCad PCB（M11-6 PCB 規格題）。日期：2026-12-06。

用系統 Python（/usr/bin/python3，帶 KiCad 9 的 pcbnew 模塊）運行，不用項目 venv。
用法：python3 -I pcb_measure.py /w/board.kicad_pcb
步驟：① kicad-cli pcb drc（項目規則由平台提供的 .kicad_pro／.kicad_dru 決定，用戶不能改）；
      ② pcbnew 讀板，輸出板框、封裝與焊盤網絡、鑽孔、走線寬度。
最後一行輸出 JSON；出錯時 {"error": "..."}。
"""
import json
import os
import subprocess
import sys


def _mm(v):
    return round(v / 1e6, 4)


def run_drc(path):
    """跑 DRC，返回 {errors:[{type,desc}], unconnected:int, warnings:int}。"""
    out = "/tmp/drc.json"
    p = subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-error", "--severity-warning",
                        "--units", "mm", "-o", out, path], capture_output=True, timeout=60)
    if not os.path.exists(out):
        raise RuntimeError("drc_failed:" + p.stderr.decode("utf-8", "replace")[-300:])
    with open(out, encoding="utf-8") as f:
        d = json.load(f)
    errs = [{"type": v.get("type", ""), "desc": v.get("description", "")[:160]}
            for v in d.get("violations", []) if v.get("severity") == "error"]
    warns = sum(1 for v in d.get("violations", []) if v.get("severity") == "warning")
    unc = [v for v in d.get("unconnected_items", []) if v.get("severity", "error") == "error"]
    return {"errors": errs[:50], "error_count": len(errs), "unconnected": len(unc), "warnings": warns}


def measure(path):
    import pcbnew  # 只在沙箱內導入

    b = pcbnew.LoadBoard(path)
    edges = [d for d in b.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]
    bb = b.GetBoardEdgesBoundingBox()
    outline = {"edges": len(edges), "x0": _mm(bb.GetLeft()), "y0": _mm(bb.GetTop()),
               "x1": _mm(bb.GetRight()), "y1": _mm(bb.GetBottom()), "area": None, "polys": 0}
    poly = pcbnew.SHAPE_POLY_SET()
    if edges and b.GetBoardPolygonOutlines(poly):
        outline["polys"] = poly.OutlineCount()
        outline["area"] = round(poly.Area() / 1e12, 3)
        pb = poly.BBox()  # 用輪廓中心線的包圍盒（GetBoardEdgesBoundingBox 含線寬）
        outline.update(x0=_mm(pb.GetLeft()), y0=_mm(pb.GetTop()), x1=_mm(pb.GetRight()), y1=_mm(pb.GetBottom()))
    fps, holes = [], []
    for f in b.GetFootprints():
        pads = []
        for p in f.Pads():
            pos = p.GetPosition()
            item = {"num": p.GetNumber(), "net": p.GetNetname(), "x": _mm(pos.x), "y": _mm(pos.y)}
            pads.append(item)
            ds = p.GetDrillSize()
            if ds.x > 0:
                holes.append({"ref": f.GetReference(), "x": _mm(pos.x), "y": _mm(pos.y),
                              "d": _mm(min(ds.x, ds.y)), "d2": _mm(max(ds.x, ds.y)),
                              "npth": p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH})
        fpos = f.GetPosition()
        fps.append({"ref": f.GetReference(), "x": _mm(fpos.x), "y": _mm(fpos.y), "pads": pads})
    tracks = []
    for t in b.GetTracks():
        kind = "via" if t.Type() == pcbnew.PCB_VIA_T else ("arc" if t.Type() == pcbnew.PCB_ARC_T else "track")
        if kind == "via":
            continue
        tracks.append({"net": t.GetNetname(), "w": _mm(t.GetWidth()), "len": _mm(t.GetLength())})
    return {"outline": outline, "footprints": fps, "holes": holes, "tracks": tracks,
            "zones": len(list(b.Zones()))}


def main():
    path = sys.argv[1]
    try:
        res = measure(path)
        res["drc"] = run_drc(path)
    except Exception as e:  # noqa: BLE001
        msg = str(e)
        res = {"error": msg[:300] if msg.startswith("drc_failed") else "parse_failed"}
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
