"""Arranque desde robot_health y reversión de cargas COM en un modelo temporal.

Ejecutar en Windows con Robot cerrado. La prueba cierra su propia instancia.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mcp import Client, StdioServerParameters
from mcp.server.mcpserver.exceptions import ToolError
from robot_structural_mcp import robot_com as rc, writes


def check_rollback(app, om):
    app.Project.New(om.IRobotProjectType.I_PT_FRAME_3D)
    case = app.Project.Structure.Cases.CreateSimple(
        1, "Test", om.IRobotCaseNature.I_CN_PERMANENT, om.IRobotCaseAnalizeType.I_CAT_STATIC_LINEAR
    )
    records = om.IRobotSimpleCase(case).Records
    kind = om.IRobotLoadRecordType.I_LRT_NODE_FORCE
    records.Get(records.New(kind)).Description = "original"

    def add(created):
        writes._track_load(records, records.New(kind), created)

    def fail(created):
        add(created)
        raise ValueError("fallo controlado")

    try:
        writes._apply_loads(records, [add, fail], lambda: records.Count, 1)
    except ToolError as exc:
        assert "retiraron 2" in str(exc), exc
        assert records.Count == 1 and records.Get(1).Description == "original"
    else:
        raise AssertionError("Se esperaba el fallo del segundo registro")


async def main():
    if rc.robot_pids():
        sys.exit("Cierra Robot antes de ejecutar la prueba.")
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "robot_structural_mcp.server"],
        cwd=str(ROOT), env={"ROBOT_MCP_AUTOSTART": "1"},
    )
    async with Client(params) as client:
        result = await client.call_tool("robot_health", {})
        data = json.loads(result.content[0].text)
        if not data.get("robot_version") or data.get("project_active") is not False:
            sys.exit(f"Robot no está listo para la prueba: {data}")
        pids = rc.robot_pids()
    if len(pids) != 1 or rc.robot_pids() != pids:
        sys.exit("Se esperaba una sola instancia estable.")
    om = rc._load_om()
    app = rc.create_application(om)
    if rc.robot_pids() != pids or app.Project.IsActive:
        sys.exit("Instancia inesperada o proyecto activo.")
    try:
        check_rollback(app, om)
        print("Arranque MCP y reversión COM correctos")
    finally:
        if rc.robot_pids() == pids and not app.Project.FileName:
            app.Quit(om.IRobotQuitOption.I_QO_DISCARD_CHANGES)


if __name__ == "__main__":
    asyncio.run(main())
