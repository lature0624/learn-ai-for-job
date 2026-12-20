# SPDX-License-Identifier: GPL-2.0-or-later（直接調用 gmsh／KiCad，獨立進程運行；見 NOTICE）
"""用途：生成 PCB 規格題的初始板（只有帶網絡的封裝，沒有板框和走線）。日期：2026-12-06（M11-6）。

用系統 Python（/usr/bin/python3，帶 KiCad 9 pcbnew）運行：python3 -I pcb_starter.py OUT.kicad_pcb PARTS_JSON
PARTS_JSON：[{ref, value, tht, pads:[[num, dx_mm, net], ...]}, ...]；封裝排在板外左側一列，用戶自己擺放。
"""
import json
import sys

import pcbnew


def main():
    out, parts = sys.argv[1], json.loads(sys.argv[2])
    b = pcbnew.BOARD()
    mm = pcbnew.FromMM
    nets = {}
    for part in parts:
        for _, _, n in part["pads"]:
            if n not in nets:
                nets[n] = pcbnew.NETINFO_ITEM(b, n)
                b.Add(nets[n])
    for i, part in enumerate(parts):
        f = pcbnew.FOOTPRINT(b)
        f.SetReference(part["ref"])
        f.SetValue(part["value"])
        b.Add(f)
        for num, dx, n in part["pads"]:
            p = pcbnew.PAD(f)
            p.SetNumber(num)
            if part["tht"]:
                p.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
                p.SetShape(pcbnew.PAD_SHAPE_RECT if num == "1" else pcbnew.PAD_SHAPE_CIRCLE)
                p.SetSize(pcbnew.VECTOR2I(mm(1.7), mm(1.7)))
                p.SetDrillSize(pcbnew.VECTOR2I(mm(1.0), mm(1.0)))
                p.SetLayerSet(p.PTHMask())
            else:
                p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
                p.SetShape(pcbnew.PAD_SHAPE_RECT)
                p.SetSize(pcbnew.VECTOR2I(mm(1.0), mm(1.2)))
                p.SetLayerSet(p.SMDMask())
            f.Add(p)
            p.SetFPRelativePosition(pcbnew.VECTOR2I(mm(dx), 0))
            p.SetNet(nets[n])
        f.SetPosition(pcbnew.VECTOR2I(mm(-30), mm(10 + 6 * i)))
    b.Save(out)


if __name__ == "__main__":
    main()
