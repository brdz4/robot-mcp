"""Prueba de fase 4 y auditoría. Ejecutar con Robot cerrado, sin proyectos abiertos."""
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


async def run(client: Client, st) -> None:
    async def read(tool, **args):
        ok, out = await call(client, "robot_" + tool, args)
        if not ok:
            raise AssertionError(f"{tool}: {out}")
        return out

    async def create(tool, **args):
        plan = await read(tool, **args)
        check(not plan["applied"], f"ensayo {tool}")
        out = await read(tool, **args, dry_run=False)
        check(out["applied"], f"aplica {tool}")
        return out

    async def reject(tool, **args):
        ok, out = await call(client, "robot_" + tool, args)
        check(not ok, f"rechazo {tool}: {str(out)[:130]}")

    check(len((await client.list_tools()).tools) == 62, "62 herramientas")
    await reject("define_mass_source", factors=[dict(case=1, factor=1.)])
    factors = [dict(case=2, factor=.25)]
    await create("define_mass_source", factors=factors)
    await reject("define_mass_source", factors=factors)
    await reject("delete_elements", kind="cases", selection="2 3")
    await reject("define_diaphragm", name="D", primary=5, secondary="6 9")
    await create("define_diaphragm", name="D1", primary=5, secondary="6to8")
    await reject("define_diaphragm", name="Repetido", primary=5, secondary="6to8")
    await reject("delete_elements", kind="nodes", selection="6")
    await create("define_diaphragm", name="D2", primary=9, secondary="10to12")
    floors = [dict(nodes=nodes, center_m=2., weight_kn=500.) for nodes in ("5to8", "9to12")]
    args = dict(direction="X", floors=floors, coefficient=.12, period_s=.5, base_m=0.)
    static = await create("create_static_seismic", name="Sx", **args)
    row = static["cases"][0]
    check([x["force_kn"] for x in row["floors"]] == [40., 80.], "distribución 40 y 80 kN")
    pair = await create("create_accidental_torsion", name="Tx", **args)
    combo = dict(name="D+L", type="SLS", factors=[dict(case=i, factor=1.) for i in (1, 2)])
    gravity = await create("create_combinations", combinations=[combo])
    modal = await create("create_modal_case", name="Modos", modes=12)
    check(modal["case"]["mass_matrix"] == "CONSISTENT", "matriz coherente con vínculos")
    nec = dict(soil="D", z=.4, fa=1.2, fd=1.2, fs=1.5, eta=2.48, short_branch=True, scale=.125)
    nums = []
    for axis in "XY":
        spec = await create("create_spectral_case", name="E" + axis, direction=axis, nec=nec)
        nums.append(spec["case"]["number"])
    result = await read("run_calculation")
    check(result["calculation"] == "COMPLETED", f"cálculo {result}")
    for item, y in zip([row, *pair["cases"]], [2., 1.8, 2.2], strict=True):
        reaction = st.Results.Nodes.Reactions.Sum(item["number"])
        check(abs(reaction.FX + 120000) < 1 and abs(reaction.MZ - 120000 * y) < 1,
              f"V=120 kN y Mz={120*y:g} kN·m, Robot {reaction.FX}, {reaction.MZ}")
    mode = await read("get_modal_results", case=modal["case"]["number"])
    check(abs(mode["total_mass_t"]["x"] - (218.135 + 90) / 9.80665) < .02, f"masa {mode['total_mass_t']}")
    audit = await read("audit_model")
    check(audit["equilibrium_cases_checked"] == 5 and not audit["counts"], f"auditoría {str(audit)[:480]}")
    x, y = nums
    params = dict(x=dict(case=x), y=dict(case=y), gravity_case=gravity["to_create"][0]["number"],
                  static_x_kn=120., static_y_kn=120., irregular=False, r=8)
    report = await read("check_seismic_model", **params)
    check(report["modal"]["passes"] and report["base_shear"]["X"]["min_ratio"] == .8, f"integral {str(report)[:510]}")
    await reject("check_seismic_model", **{**params, "y": dict(case=x)})
    await reject("create_static_seismic", name="Otro", dry_run=False, **args)
    adjusted = await create("scale_spectrum", name="Ex ajustado", case=x, direction="X", static_shear_kn=200., irregular=True)
    scaled = adjusted["to_create"][0]["number"]
    shear = abs(st.Results.Nodes.Reactions.Sum(scaled).FX) / 1000
    check(abs(shear - 170.) < .01, f"espectro 85% de 200 = {shear:.4f} kN")

    regular = await create("scale_spectrum", name="Ey ajustado", case=y, direction="Y", static_shear_kn=120., irregular=False)
    check(abs(regular["adjusted_shear_kn"] - 96.) < .01, "espectro Y al 80 %")
    await reject("scale_spectrum", name="Mal", case=y, direction="X", static_shear_kn=120., irregular=False)
    await reject("define_diaphragm", name="D3", primary=1, secondary="2 3 4", dry_run=False)
    st.Nodes.Create(13, 0., 0., 3.)
    st.Nodes.Create(14, 10., 0., 3.)
    st.Nodes.Create(15, 10., 0., 6.)
    st.Bars.Create(17, 14, 15)
    st.Bars.Create(18, 5, 1)
    lt = om.IRobotLabelType
    offset = st.Labels.Create(lt.I_LT_BAR_OFFSET, "Offset MCP")
    om.IRobotBarOffsetData(offset.Data).Start.UZ = .15
    st.Labels.Store(offset)
    om.IRobotBar(st.Bars.Get(9)).SetOffset("Offset MCP", False)
    section = st.Labels.Get(lt.I_LT_BAR_SECTION, "V 30x50")
    om.IRobotBarSectionData(section.Data).Concrete.SetReduction(False, 1., 1., 1.)
    st.Labels.Store(section)
    records = om.IRobotSimpleCase(st.Cases.Get(2)).Records
    rec = records.Create(om.IRobotLoadRecordType.I_LRT_BAR_UNIFORM)
    rec.SetValue(int(om.IRobotBarUniformRecordValues.I_BURV_PZ), -10000.)
    for n in range(9, 17):
        rec.Objects.AddOne(n)
    audit = await read("audit_model", limit=1)
    expected = {"duplicate_nodes", "isolated_node", "unsupported_component", "overlap", "local_axes", "duplicate_load",
                "check_cracked_inertia", "offset"}
    check(expected <= set(audit["counts"]) and audit["next_offset"] == 1, f"defectos {audit}")
    check(audit["equilibrium_cases_checked"] == 0, "sin equilibrio con resultados caducados")


async def main() -> int:
    if rc.robot_process_count():
        sys.exit("Cierra Robot antes de ejecutar la prueba.")
    app = rc.start_application(om)
    try:
        app.Visible = 1
        app.Interactive = 0
        subprocess.run([sys.executable, str(ROOT / "tests" / "make_fixture.py"), "--no-panel"], check=True)
        st = app.Project.Structure
        assert rc.robot_process_count() == 1
        params = StdioServerParameters(command=sys.executable, args=["-m", "robot_structural_mcp.server"], cwd=str(ROOT), env={})
        async with Client(params) as client:
            await run(client, st)
    finally:
        app.Quit(om.IRobotQuitOption.I_QO_DISCARD_CHANGES)
    time.sleep(6)
    failed = [msg for ok,msg in checks if not ok]
    print(f"{len(checks)-len(failed)}/{len(checks)} correctas | procesos de Robot: {rc.robot_process_count()}")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
