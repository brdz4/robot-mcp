"""Preparación sísmica de pórticos, NEC-SE-DS 2015."""
from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from .results import _cases, _results
from .robot_com import Session, enum_name, num, on_robot
from .schema import WRITE, DiscardResults, DryRun
from .writes import (
    CombinationIn, FactorIn, LabelName, Positive, _Strict, _case_table, _combinations,
    _execute, _free_numbers, _resolve, mass_cases,
)


class Floor(_Strict):
    nodes: str = Field(min_length=1, description="Nudos del diafragma, incluidos ambos bordes de la planta.")
    weight_kn: Positive
    center_m: float = Field(allow_inf_nan=False, description="Coordenada global del CM transversal al sismo (Y para X y X para Y).")


Floors = Annotated[list[Floor], Field(min_length=1, max_length=100)]
Axis = Literal["X", "Y"]
Coefficient = Annotated[float, Field(gt=0, le=2, description="C = I·Sa/(R·ΦP·ΦE)")]
Base = Annotated[float, Field(allow_inf_nan=False)]


def distribution(period_s: float, heights: list[float], weights: list[float]) -> tuple[float, list[float]]:
    k = max(1., min(2., .75 + .5 * period_s))
    terms = [w * h**k for w, h in zip(weights, heights, strict=True)]
    total = sum(terms)
    if not math.isfinite(total) or total <= 0:
        raise ToolError("Revisa alturas y pesos sísmicos.")
    return k, [t / total for t in terms]


def _nodes(s: Session, text: str) -> dict[int, Any]:
    selection, count, missing = _resolve(s, s.om.IRobotObjectType.I_OT_NODE, text, "nudos")
    if missing or count > 500:
        raise ToolError("Indica hasta 500 nudos existentes por piso.")
    ids = [selection.Get(i) for i in range(1, count + 1)]
    nodes = {n: s.om.IRobotNode(s.structure.Nodes.Get(n)) for n in ids}
    if max(v.Z for v in nodes.values()) - min(v.Z for v in nodes.values()) > 1e-5:
        raise ToolError("Los nudos de un piso deben estar en la misma cota.")
    return nodes


def _static(s: Session, name: str, direction: Axis, floors: Floors, base_m: float, period_s: float,
            coefficient: float, torsion: bool, dry_run: bool, discard_results: bool) -> dict[str, Any]:
    om, server = s.om, s.structure.Cases
    existing = {x.strip().lower() for x, _ in _case_table(s).values()}
    take = _free_numbers(server, set())
    edges, heights = [], []
    for floor in floors:
        nodes = _nodes(s, floor.nodes)
        h = next(iter(nodes.values())).Z - base_m
        if h <= 0 or (heights and h <= heights[-1] + 1e-5):
            raise ToolError("Ordena los pisos de abajo hacia arriba, por encima de la base.")
        heights.append(h)
        coords = {n: node.Y if direction == "X" else node.X for n, node in nodes.items()}
        lo, hi = min(coords.values()), max(coords.values())
        if hi - lo < 1e-5:
            raise ToolError("Incluye las dos líneas extremas del diafragma transversal.")
        edges.append((lo, hi, coords))
    weights = [f.weight_kn for f in floors]
    k, fractions = distribution(period_s, heights, weights)
    shear = coefficient * sum(weights)
    cases = []
    for sign in ([-1, 1] if torsion else [0]):
        title = name + (f" e{sign * 5:+}%" if sign else "")
        if len(title) > 60 or title.lower() in existing:
            raise ToolError(f"Nombre repetido o demasiado largo: {title}.")
        rows = []
        for i, (lo, hi, coords) in enumerate(edges):
            e = sign * .05 * (hi - lo)
            target = floors[i].center_m + e
            if not lo <= target <= hi:
                raise ToolError(f"CM desplazado fuera del ancho seleccionado en piso {i + 1}.")
            force = shear * fractions[i]
            # Dos líneas de carga conservan la fuerza y el momento sin imponer un par nodal.
            ratio = (target - lo) / (hi - lo)
            loads = {}
            for edge, share in ((lo, 1 - ratio), (hi, ratio)):
                ids = [n for n, x in coords.items() if x == edge]
                if share:
                    loads.update({n: force * share / len(ids) for n in ids})
            rows.append(dict(height_m=heights[i], force_kn=force, eccentricity_m=e, resultant_m=target, loads_kn=loads))
        if sum(len(row["loads_kn"]) for row in rows) > 1000:
            raise ToolError("Usa hasta 1000 nudos de borde por caso.")
        cases.append(dict(name=title, number=take(), floors=rows))
    plan = dict(direction=direction, k=k, weight_kn=sum(weights), base_shear_kn=shear, cases=cases)

    def apply() -> dict[str, Any]:
        created = []
        component = int(getattr(om.IRobotNodeForceRecordValues, "I_NFRV_F" + direction))
        try:
            for item in cases:
                number = item["number"]
                case = server.CreateSimple(number, item["name"], om.IRobotCaseNature.I_CN_SEISMIC,
                                           om.IRobotCaseAnalizeType.I_CAT_STATIC_LINEAR)
                created.append(number)
                expected = [(n, f * 1000) for row in item["floors"] for n, f in row["loads_kn"].items()]
                for n, force in expected:
                    rec = case.Records.Create(om.IRobotLoadRecordType.I_LRT_NODE_FORCE)
                    rec.Objects.AddOne(n)
                    rec.SetValue(component, force)
                saved = om.IRobotSimpleCase(server.Get(number))
                if saved.Records.Count != len(expected) or str(saved.Name) != item["name"]:
                    raise ToolError("Robot no confirmó el caso sísmico.")
                for j, (n, force) in enumerate(expected, 1):
                    rec = saved.Records.Get(j)
                    if rec.Objects.Count != 1 or rec.Objects.Get(1) != n or not math.isclose(rec.GetValue(component), force):
                        raise ToolError("La fuerza guardada difiere del plan.")
        except Exception:
            for number in reversed(created):
                server.Delete(number)
            raise
        return {"created": len(created)}

    return _execute(s, dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply)


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_create_static_seismic", title="Sismo estático equivalente NEC", annotations=WRITE)
    async def robot_create_static_seismic(name: LabelName, direction: Axis, floors: Floors, base_m: Base,
                                          period_s: Positive, coefficient: Coefficient, dry_run: DryRun = True,
                                          discard_results: DiscardResults = False) -> dict[str, Any]:
        """NEC-SE-DS §6.3.2 y §6.3.5. Crea un caso +X o +Y. Pisos ascendentes con diafragma rígido,
        pesos reactivos y centros de masa del proyecto. Fuerzas en las líneas extremas, sin torsión accidental."""
        return await on_robot(lambda s: _static(s, name, direction, floors, base_m, period_s, coefficient,
                                                False, dry_run, discard_results))

    @mcp.tool(name="robot_create_accidental_torsion", title="Torsión accidental estática NEC", annotations=WRITE)
    async def robot_create_accidental_torsion(name: LabelName, direction: Axis, floors: Floors, base_m: Base,
                                              period_s: Positive, coefficient: Coefficient, dry_run: DryRun = True,
                                              discard_results: DiscardResults = False) -> dict[str, Any]:
        """NEC-SE-DS §6.3.7. Dos casos completos con CM ±5 % del ancho transversal de cada diafragma rígido.
        Selecciona ambos bordes. No sumar al caso centrado. No incluye amplificación torsional Ax."""
        return await on_robot(lambda s: _static(s, name, direction, floors, base_m, period_s, coefficient,
                                                True, dry_run, discard_results))

    @mcp.tool(name="robot_define_mass_source", title="Convertir cargas gravitatorias en masa", annotations=WRITE)
    async def robot_define_mass_source(factors: Annotated[list[FactorIn], Field(min_length=1, max_length=30)],
                                       dry_run: DryRun = True, discard_results: DiscardResults = False) -> dict[str, Any]:
        """Añade casos estáticos de gravedad −Z a las masas XYZ de Robot. Factores positivos del proyecto
        (NEC-SE-DS §6.1.7). Mantén el peso propio por densidad separado para no duplicarlo."""
        def work(s: Session) -> dict[str, Any]:
            om, server = s.om, s.structure.Cases
            table, used = _case_table(s), mass_cases(s)
            records = om.IRobotSimpleCase(server.Get(-1)).Records
            for f in factors:
                if f.factor <= 0 or not math.isfinite(f.factor) or f.case in used:
                    raise ToolError("Indica factores positivos y casos sin conversión previa ni repetida.")
                used.add(f.case)
                if f.case not in table or enum_name(server.Get(f.case).AnalizeType) != "STATIC_LINEAR":
                    raise ToolError(f"El caso {f.case} debe ser estático lineal.")
                loads = om.IRobotSimpleCase(server.Get(f.case)).Records
                if not loads.Count or any(enum_name(loads.Get(i).Type) in ("DEAD", "BAR_DEAD")
                                          for i in range(1, loads.Count + 1)):
                    raise ToolError("Separa el peso propio y selecciona casos con cargas adicionales.")

            def apply() -> dict[str, Any]:
                start = records.Count
                try:
                    for i, f in enumerate(factors, start + 1):
                        rec = records.Create(om.IRobotLoadRecordType.I_LRT_MASS_ACTIVATION)
                        data = dict(INPUT_DIR_X=1, INPUT_DIR_Y=1, INPUT_DIR_Z=1, FACTOR=f.factor,
                                    CASE_NUM=f.case, ACTIVATION_DIR=2, SIGN=-1)
                        for key, value in data.items():
                            rec.SetValue(int(getattr(om.IRobotMassActivationRecordValues, "I_MARV_" + key)), float(value))
                        saved = records.Get(i)
                        for key, value in data.items():
                            idx = int(getattr(om.IRobotMassActivationRecordValues, "I_MARV_" + key))
                            if not math.isclose(saved.GetValue(idx), value):
                                raise ToolError(f"Conversión no confirmada: {key}.")
                except Exception:
                    for j in range(records.Count, start, -1):
                        records.Delete(j)
                    raise
                return {"created": len(factors)}

            plan = {"source": "-Z", "mass_axes": "XYZ", "factors": [f.model_dump() for f in factors]}
            return _execute(s, dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply)
        return await on_robot(work)

    @mcp.tool(name="robot_define_diaphragm", title="Diafragma rígido horizontal por nivel", annotations=WRITE)
    async def robot_define_diaphragm(name: LabelName, primary: Annotated[int, Field(ge=1)], secondary: str,
                                     dry_run: DryRun = True, discard_results: DiscardResults = False) -> dict[str, Any]:
        """Vincula UX, UY y RZ de nudos coplanares de un pórtico a un nudo principal del piso.
        No superponer a restricciones de paneles ni vínculos existentes."""
        def work(s: Session) -> dict[str, Any]:
            om, st = s.om, s.structure
            links, lt = st.Nodes.RigidLinks, om.IRobotLabelType.I_LT_NODE_RIGID_LINK
            slaves = _nodes(s, secondary)
            master = _nodes(s, str(primary))[primary]
            if primary in slaves or any(abs(v.Z - master.Z) > 1e-5 for v in slaves.values()):
                raise ToolError("El principal debe ser distinto y coplanar con los secundarios.")
            if st.Labels.Exist(lt, name) or any(links.Find(n) > 0 for n in [primary, *slaves]):
                raise ToolError("Etiqueta o nudos ya utilizados por un vínculo rígido.")
            for n in _case_table(s):
                case = st.Cases.Get(n)
                if enum_name(case.AnalizeType) == "DYNAMIC_MODAL":
                    params = om.IRobotModalAnalysisParams(om.IRobotSimpleCase(case).GetAnalysisParams())
                    if params.MassMatrix != om.IRobotModalAnalysisMassMatrixType.I_MAMMT_CONSISTENT:
                        raise ToolError("Usa una matriz de masas coherentes en el caso modal antes de añadir vínculos.")
            dofs = dict(UX=True, UY=True, UZ=False, RX=False, RY=False, RZ=True)

            def apply() -> dict[str, Any]:
                label = st.Labels.Create(lt, name)
                data = om.IRobotNodeRigidLinkData(label.Data)
                for key, value in dofs.items():
                    setattr(data, key, value)
                st.Labels.Store(label)
                if not links.Set(primary, " ".join(map(str, slaves)), name):
                    raise ToolError(f"Robot rechazó el vínculo. Revisa la etiqueta {name}.")
                index = links.Find(primary)
                saved = om.IRobotNodeRigidLinkData(st.Labels.Get(lt, name).Data)
                if (not index or links.Get(index).LabelName != name or any(links.Find(n) != index for n in slaves)
                        or any(getattr(saved, key) != v for key, v in dofs.items())):
                    raise ToolError(f"Revisa el vínculo {name}: Robot no confirmó todos los datos.")
                return {"link": index}

            plan = dict(name=name, primary=primary, secondary=list(slaves), elevation_m=master.Z, dofs=dofs)
            return _execute(s, dry_run=dry_run, discard_results=discard_results, plan=plan, apply=apply)
        return await on_robot(work)

    @mcp.tool(name="robot_scale_spectrum", title="Ajustar respuesta espectral por cortante basal", annotations=WRITE)
    async def robot_scale_spectrum(name: LabelName, case: Annotated[int, Field(ge=1)], direction: Axis,
                                    static_shear_kn: Positive, irregular: bool, dry_run: DryRun = True) -> dict[str, Any]:
        """NEC-SE-DS §6.2.2. Crea una combinación de respuesta escalada del espectro reducido calculado.
        No modifica la curva ni reduce la respuesta. Usa la combinación o el factor una sola vez."""
        def work(s: Session) -> dict[str, Any]:
            res, _ = _results(s)
            if _cases(s, str(case), strict=True)[0]["analysis"] != "DYNAMIC_SPECTRAL":
                raise ToolError("Selecciona un caso espectral.")
            reactions = res.Nodes.Reactions.Sum(case)
            shear = abs(getattr(reactions, "F" + direction)) / 1000
            if shear <= 0 or shear < max(abs(reactions.FX), abs(reactions.FY)) / 1000:
                raise ToolError("Cortante nulo o dirección distinta del eje dominante.")
            target = (.85 if irregular else .80) * static_shear_kn
            factor = max(1., target / shear)
            if not math.isfinite(factor):
                raise ToolError("El factor de ajuste excede el rango numérico.")
            combo = CombinationIn(name=name, nature="SEISMIC", factors=[FactorIn(case=case, factor=factor)])
            out = _combinations(s, [combo], dry_run)
            if out["applied"]:
                number = out["to_create"][0]["number"]
                after = abs(getattr(res.Nodes.Reactions.Sum(number), "F" + direction)) / 1000
                if not math.isclose(after, shear * factor, rel_tol=1e-6, abs_tol=1e-5):
                    raise ToolError(f"Se creó la combinación {number}, pero su cortante difiere del plan. Revísala en Robot.")
                out["adjusted_shear_kn"] = num(after)
            return dict(out, direction=direction, raw_shear_kn=num(shear), target_kn=target, factor=factor)
        return await on_robot(work)
