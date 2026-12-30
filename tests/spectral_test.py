"""Prueba de paneles y análisis espectral. Ejecutar con Robot cerrado, sin proyectos abiertos."""
from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import clr  # noqa: E402
from mcp import Client, StdioServerParameters  # noqa: E402

from design_test import call, check, checks  # noqa: E402
from robot_structural_mcp import robot_com as rc  # noqa: E402

clr.AddReference(rc.interop_path())
import RobotOM as om  # type: ignore[import-not-found]  # noqa: E402


async def run(client: Client, material: str) -> None:
    async def create(tool, args):
        ok, out = await call(client, tool, args)
        check(ok and not out["applied"], f"ensayo {args['name']} {'' if ok else out}")
        if not ok:
            return {}
        ok, out = await call(client, tool, {**args, "dry_run": False})
        check(ok and out["applied"], f"creación {args['name']} {str(out)[:220]}")
        return out if ok else {}

    thickness = "robot_define_panel_thickness"
    model = "robot_define_panel_calc_model"
    modal = "robot_create_modal_case"
    spectral = "robot_create_spectral_case"
    slab = {"name": "Losa MCP 16", "material": material, "thickness_cm": 16}
    await create(thickness, slab)
    ok, _ = await call(client, thickness, slab)
    check(not ok, "rechaza espesor duplicado")
    await create(model, {"name": "Lamina MCP", "load_transfer": "ANALYTICAL_FINITE_ELEMENTS"})
    await create(model, {"name": "Reparto MCP", "load_transfer": "SIMPLIFIED_TWO_WAY", "diaphragm": "RIGID"})
    square = [{"x": x, "y": y, "z": 6.0} for x, y in ((0, 0), (5, 0), (5, 4), (0, 4))]
    panel = {"points": square, "thickness": slab["name"], "calc_model": "Lamina MCP", "number": 101}
    ok, out = await call(client, "robot_create_panel", panel)
    check(ok and not out["applied"], "ensayo de panel")
    ok, out = await call(client, "robot_create_panel", {**panel, "dry_run": False})
    check(ok and out["panel_after"]["calc_model"] == "Lamina MCP", f"panel con etiquetas nuevas {str(out)[:180]}")
    ok, out = await call(client, "robot_list_panels", {"selection": "101"})
    check(ok and out["items"][0]["thickness_cm"] == 16 and out["items"][0]["calc_model"]["finite_elements"], "relectura 16 cm y lámina")
    nec = dict(soil="D", z=0.4, fa=1.2, fd=1.2, fs=1.5, eta=2.48, short_branch=True, scale=0.125)
    args = {"name": "Ex", "direction": "X", "nec": nec}
    ok, out = await call(client, spectral, args)
    check(not ok and "modal" in str(out), f"sin base modal {str(out)[:140]}")
    ok, _ = await call(client, spectral, {"name": "Mal", "direction": "X", "points_s_m_s2": [[0, 1], [0, 2]]})
    check(not ok, "rechaza periodos duplicados")
    base = await create(modal, {"name": "Modos", "modes": 12})
    ok, _ = await call(client, modal, {"name": "Segunda", "modes": 3})
    check(not ok, "rechaza segunda base modal")
    x = await create(spectral, args)
    check(x.get("points_verified") in ("before_save_only", "after_save"), "indica alcance de la verificación de puntos")
    y = await create(spectral, {**args, "direction": "Y", "name": "Ey"})
    twice = await create(spectral, {"name": "Ex2", "direction": "X", "nec": {**nec, "scale": 0.25}})
    custom = await create(spectral, {"name": "Plano", "direction": "X", "points_s_m_s2": [[0, 1], [1, 1], [4, 1]]})
    if not all((base,x,y,twice,custom)):
        return
    m, a, b, c, d = [data["case"]["number"] for data in (base,x,y,twice,custom)]
    ok, out = await call(client, "robot_delete_elements", {"kind":"cases", "selection":str(m)})
    check(not ok and "espectrales" in str(out), "protege la base modal")
    ok, out = await call(client, "robot_run_calculation", {})
    check(ok and out["calculation"] == "COMPLETED", f"cálculo {out}")
    ok, out = await call(client, "robot_get_modal_results", {"case":m})
    check(ok and out["modes_count"] == 12 and out["modes"][0]["period_s"] > 0, f"modos {str(out)[:390]}")
    check(ok and all(out["cumulative_mass_pct"][k] >= 90 for k in ("ux", "uy")), "masa modal horizontal ≥ 90 %")
    ok, out = await call(client, "robot_get_reactions", {"cases":f"{a} {b} {c} {d}", "limit":1})
    print(out["totals"] if ok else out)
    if ok:
        rx,ry,r2,flat = out["totals"]
        check(abs(rx["sum_fx_kn"]) > 1 and abs(rx["sum_fy_kn"]) < 0.1, "espectro X")
        check(abs(ry["sum_fy_kn"]) > 1 and abs(ry["sum_fx_kn"]) < 0.1, "espectro Y")
        check(abs(r2["sum_fx_kn"] - 2 * rx["sum_fx_kn"]) < 0.005, "doble escala, doble cortante")
        check(abs(flat["sum_fx_kn"]) > 1, "espectro tabulado")
    else:
        check(False, "reacciones espectrales")
    ok, out = await call(client, spectral, {**args, "name":"Ex3", "dry_run":False})
    check(not ok and "discard_results" in str(out), "protege resultados vigentes")


async def main() -> int:
    if rc.robot_process_count():
        sys.exit("Cierra Robot antes de ejecutar la prueba.")
    app = rc.start_application(om)
    try:
        app.Visible = 1
        app.Interactive = 0
        subprocess.run([sys.executable, str(ROOT / "tests" / "make_fixture.py")], check=True)
        st = app.Project.Structure
        assert rc.robot_process_count() == 1 and st.Objects.Exist(100)
        material = str(om.IRobotThicknessData(st.Labels.Get(om.IRobotLabelType.I_LT_PANEL_THICKNESS, "Losa 20").Data).MaterialName)
        params = StdioServerParameters(command=sys.executable, args=["-m", "robot_structural_mcp.server"], cwd=str(ROOT), env={})
        async with Client(params) as client:
            await run(client, material)
    finally:
        app.Quit(om.IRobotQuitOption.I_QO_DISCARD_CHANGES)
    time.sleep(6)
    failed = [msg for ok,msg in checks if not ok]
    print(f"{len(checks)-len(failed)}/{len(checks)} correctas | procesos de Robot: {rc.robot_process_count()}")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
