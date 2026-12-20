# SPDX-License-Identifier: GPL-2.0-or-later（直接調用 gmsh／KiCad，獨立進程運行；見 NOTICE）
"""用途：在沙箱內量測一個 STEP 文件（由 cad.py 以獨立進程調用，輸出 JSON 到 stdout）。日期：2026-12-06（M11-6）。

量測內容（單位 mm，按 B-rep 精確計算，不網格化）：
  solids   實體個數；volume 總體積；bbox 包圍盒 [xmin,ymin,zmin,xmax,ymax,zmax]
  holes    圓柱孔：同軸同半徑的圓柱面合併，角度覆蓋 ≥ 350° 且軸線上為空、孔壁外側為實體才算孔；
           每孔 {c:[軸線中點 x,y,z], axis:[單位向量], d:直徑, depth:軸向長度}
用法：python -I step_measure.py <文件>；失敗時輸出 {"error": "..."} 並以 1 退出。
"""
import json
import math
import sys


def _fit_circle(pts):
    """平面點最小二乘擬合圓（Kasa 法），返回 (cx, cy, r)。"""
    n = len(pts)
    sx = sum(p[0] for p in pts); sy = sum(p[1] for p in pts)
    sxx = sum(p[0] ** 2 for p in pts); syy = sum(p[1] ** 2 for p in pts); sxy = sum(p[0] * p[1] for p in pts)
    sz = [p[0] ** 2 + p[1] ** 2 for p in pts]
    sxz = sum(p[0] * z for p, z in zip(pts, sz)); syz = sum(p[1] * z for p, z in zip(pts, sz)); szz = sum(sz)
    # 解 [sxx sxy sx; sxy syy sy; sx sy n] [a b c]^T = [sxz syz szz]
    m = [[sxx, sxy, sx, sxz], [sxy, syy, sy, syz], [sx, sy, n, szz]]
    for i in range(3):
        piv = max(range(i, 3), key=lambda r: abs(m[r][i]))
        m[i], m[piv] = m[piv], m[i]
        if abs(m[i][i]) < 1e-12:
            raise ValueError("degenerate")
        for r in range(3):
            if r != i:
                f = m[r][i] / m[i][i]
                m[r] = [a - f * b for a, b in zip(m[r], m[i])]
    a, b, c = (m[i][3] / m[i][i] for i in range(3))
    cx, cy = a / 2, b / 2
    return cx, cy, math.sqrt(max(c + cx * cx + cy * cy, 0))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _norm(a):
    n = math.sqrt(_dot(a, a))
    return [x / n for x in a] if n > 1e-12 else None


def _basis(axis):
    t = [1, 0, 0] if abs(axis[0]) < 0.9 else [0, 1, 0]
    e1 = _norm(_cross(axis, t))
    return e1, _cross(axis, e1)


def measure(path):
    import gmsh
    gmsh.initialize(["-noenv"], readConfigFiles=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
        ents = gmsh.model.occ.importShapes(path)
        gmsh.model.occ.synchronize()
        vols = [t for d, t in ents if d == 3]
        if not vols:
            return {"error": "文件里没有实体（只有曲面或线框）"}
        volume = sum(gmsh.model.occ.getMass(3, t) for t in vols)
        bb = [math.inf] * 3 + [-math.inf] * 3
        for t in vols:
            b = gmsh.model.getBoundingBox(3, t)
            bb = [min(bb[i], b[i]) for i in range(3)] + [max(bb[i + 3], b[i + 3]) for i in range(3)]
        cyl = []  # (面 tag, 軸, 圓心3D, r, u 跨度, 軸向區間)
        for d, t in gmsh.model.getEntities(2):
            if gmsh.model.getType(2, t) != "Cylinder":
                continue
            lo, hi = gmsh.model.getParametrizationBounds(2, t)
            us = [lo[0] + (hi[0] - lo[0]) * i / 11 for i in range(12)]
            vs = [lo[1] + (hi[1] - lo[1]) * j / 2 for j in range(3)]
            par = [x for u in us for v in vs for x in (u, v)]
            xyz = gmsh.model.getValue(2, t, par)
            nrm = gmsh.model.getNormal(t, par)
            pts = [xyz[i:i + 3] for i in range(0, len(xyz), 3)]
            ns = [nrm[i:i + 3] for i in range(0, len(nrm), 3)]
            axis = None
            for i in range(len(ns)):  # 圓柱面法向都垂直於軸：取兩個不平行法向叉乘
                for j in range(i + 1, len(ns)):
                    c = _norm(_cross(ns[i], ns[j]))
                    if c and abs(_dot(ns[i], ns[j])) < 0.95:
                        axis = c
                        break
                if axis:
                    break
            if not axis:
                continue
            k = max(range(3), key=lambda i: abs(axis[i]))
            if axis[k] < 0:
                axis = [-x for x in axis]
            e1, e2 = _basis(axis)
            try:
                cx, cy, r = _fit_circle([(_dot(p, e1), _dot(p, e2)) for p in pts])
            except ValueError:
                continue
            ax = [_dot(p, axis) for p in pts]
            u_span = abs(hi[0] - lo[0])
            centre = [cx * e1[i] + cy * e2[i] for i in range(3)]
            cyl.append((t, axis, centre, r, u_span, min(ax), max(ax)))
        groups = []
        for c in cyl:
            for g in groups:
                h = g[0]
                diff = [c[2][i] - h[2][i] for i in range(3)]
                off = _cross(diff, h[1])  # 圓心連線垂直於軸的分量
                if abs(_dot(c[1], h[1])) > 0.999 and abs(c[3] - h[3]) < 1e-3 and math.sqrt(_dot(off, off)) < 1e-3:
                    g.append(c)
                    break
            else:
                groups.append([c])
        holes = []
        vt = vols[0] if len(vols) == 1 else None
        for g in groups:
            span = sum(c[4] for c in g)
            if span < math.radians(350):
                continue
            axis, centre, r = g[0][1], g[0][2], g[0][3]
            a0, a1 = min(c[5] for c in g), max(c[6] for c in g)
            mid = (a0 + a1) / 2
            p_axis = [centre[i] + axis[i] * (mid - _dot(centre, axis)) for i in range(3)]
            e1, _ = _basis(axis)
            p_wall = [p_axis[i] + e1[i] * (r + min(0.2, r * 0.2)) for i in range(3)]
            inside = (lambda p: any(gmsh.model.isInside(3, t, p) > 0 for t in vols)) if vt is None else \
                (lambda p: gmsh.model.isInside(3, vt, p) > 0)
            if inside(p_axis) or not inside(p_wall):
                continue  # 凸台／圓柱外表面，不是孔
            holes.append({"c": [round(x, 4) for x in p_axis], "axis": [round(x, 6) for x in axis],
                          "d": round(2 * r, 4), "depth": round(a1 - a0, 4)})
        return {"solids": len(vols), "volume": round(volume, 4), "bbox": [round(x, 4) for x in bb], "holes": holes}
    finally:
        gmsh.finalize()


if __name__ == "__main__":
    try:
        out = measure(sys.argv[1])
    except Exception as e:  # noqa: BLE001 — 任何解析錯誤都只回報給用戶「文件無法解析」
        out = {"error": "文件无法解析：" + type(e).__name__}
    print(json.dumps(out, ensure_ascii=False))
    sys.exit(1 if "error" in out else 0)
