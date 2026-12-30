"""Pórticos especiales rectangulares. Resistencias a partir del acero colocado, N y mm."""
from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from .design import _interaction, column_curve, moment_capacity
from .results import _cases, _check_budget, _results
from .robot_com import Session, enum_name, num, on_robot, section_item
from .schema import READ_ONLY, Cases

Id = Annotated[int, Field(gt=0)]
Area = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Face = Annotated[float, Field(ge=0, allow_inf_nan=False, description="Del nudo a la cara del apoyo, en cm.")]
Fc = Annotated[float, Field(ge=21, le=80, description="f'c común en MPa.")]
Fy = Annotated[float, Field(ge=240, le=550, description="Fluencia del acero en MPa.")]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class BeamSteel(_Input):
    top_cm2: Area
    bottom_cm2: Area


class BeamEnd(BeamSteel):
    bar: Id
    cover_cm: Area = Field(description="Distancia al centro del acero, igual arriba y abajo.")


class ColumnSteel(_Input):
    total_cm2: Area
    bars_per_face: int = Field(ge=2, le=12, description="Incluye esquinas. Barras iguales y equidistantes.")


class ColumnEnd(ColumnSteel):
    bar: Id
    cover_cm: Area
    face_cm: Face


class BeamSpan(_Input):
    start: BeamSteel
    end: BeamSteel
    wu_kn_m: float = Field(ge=0, description="Carga uniforme mayorada hacia abajo, incluido sismo vertical si corresponde.")


def _uls(s: Session, cases: str) -> list[dict[str, Any]]:
    rows = _cases(s, cases, strict=True)
    server = s.structure.Cases
    seismic = False
    for row in rows:
        if row["analysis"] != "COMB":
            raise ToolError(f"El caso {row['number']} no es una combinación última ULS.")
        combo = s.om.IRobotCaseCombination(server.Get(row["number"]))
        if enum_name(combo.CombinationType) != "ULS" or combo.Quadratic:
            raise ToolError(f"Se requiere combinación lineal ULS. Revisa el caso {row['number']}.")
        if not seismic:
            factors = combo.CaseFactors
            for i in range(1, factors.Count + 1):
                factor = factors.Get(i)
                component = server.Get(factor.CaseNumber)
                if factor.Factor and (enum_name(component.Nature) == "SEISMIC"
                                      or enum_name(component.AnalizeType) in ("DYNAMIC_SPECTRAL", "DYNAMIC_SEISMIC")):
                    seismic = True
                    break
    if not seismic:
        raise ToolError("Incluye combinaciones ULS con componente sísmica directa de Robot en ambos sentidos.")
    return rows


def _capacity(curve: list[tuple[float, float]], pu: float) -> float:
    moment = moment_capacity(curve, pu)
    if moment is None or not math.isfinite(moment) or moment <= 0:
        raise ToolError(f"Sin capacidad de flexión para Pu={pu/1000:.2f} kN. Revisa la sección y el armado.")
    return moment


def beam_moments(b: float, h: float, cover: float, steel: BeamSteel, fc: float, fy: float) -> tuple[float, float]:
    """Magnitudes con tracción superior e inferior, respectivamente. Compatibilidad, Pu=0."""
    top, bottom = steel.top_cm2 * 100, steel.bottom_cm2 * 100
    if max(top, bottom) > 0.025 * b * (h - cover):
        raise ToolError("El armado de viga supera ρ=0.025. Revisa ACI 318-19 §18.6.3.1.")
    def strength(compression: float, tension: float) -> float:
        layers = [(cover, compression), (h - cover, tension)]
        return _capacity(_interaction(b, h, layers, fc, fy, nominal=True), 0.0)

    return strength(bottom, top), strength(top, bottom)


def _column_curve(b: float, h: float, cover: float, steel: ColumnSteel, fc: float, fy: float):
    rho = steel.total_cm2 * 100 / (b * h)
    if not 0.01 <= rho <= 0.03:
        raise ToolError(f"ρg={rho:.3%} fuera de 1–3 % (NEC-SE-HM §4.3.3).")
    return column_curve(b, h, cover, rho, steel.bars_per_face, fc, fy, nominal=True)


def max_probable(curve: list[tuple[float, float]], loads: list[float]) -> tuple[float, float]:
    """El pico en el intervalo de Pu puede quedar entre dos combinaciones."""
    low, high = min(loads), max(loads)
    ends = [(_capacity(curve, p), p) for p in (low, high)]
    return max(ends + [(m, p) for m, p in curve if low < p < high])


def _shear(ve: float, vu: float, width: float, d: float, fc: float, fyt: float, phi: float) -> dict[str, Any]:
    # Hipótesis conservadora en ambos extremos: no se acredita resistencia del hormigón.
    demand = max(ve, vu)
    vs = demand / phi
    minimum = max(0.062 * math.sqrt(fc), 0.35) * width / fyt
    limit = 0.66 * math.sqrt(fc) * width * d
    return {"ve_kn": num(ve / 1000), "vu_analysis_kn": num(vu / 1000), "design_kn": num(demand / 1000),
            "vc_kn": 0, "phi": phi, "phi_vs_max_kn": num(phi * limit / 1000),
            "av_s_required_cm2_m": num(10 * max(vs / (fyt * d), minimum)),
            "within_section_limit": vs <= limit}


def _member(s: Session, number: int, cover: float, column: bool | None):
    om, bars, lt = s.om, s.structure.Bars, s.om.IRobotLabelType
    if not bars.Exist(number):
        raise ToolError(f"No existe la barra {number}.")
    bar = om.IRobotBar(bars.Get(number))
    if (bar.InactiveBar or bar.TrussBar or bar.HasLabel(lt.I_LT_BAR_RELEASE)
            or bar.HasLabel(lt.I_LT_BAR_OFFSET) or not bar.HasLabel(lt.I_LT_BAR_SECTION)):
        raise ToolError(f"Barra {number}: se requiere barra activa con sección, sin articulaciones ni excentricidades.")
    info = section_item(s, bar.GetLabel(lt.I_LT_BAR_SECTION))
    if info["shape"] not in ("CONCR_BEAM_RECT", "CONCR_COL_R"):
        raise ToolError(f"Barra {number}: solo secciones rectangulares de hormigón.")
    b, h = info["b_cm"] * 10, info["h_cm"] * 10
    if 2 * cover >= min(b, h):
        raise ToolError(f"Barra {number}: revisa la distancia de la cara al centro del acero.")
    # Filas de la matriz: ejes locales x, y, z expresados en globales.
    matrix = bar.GetLocalMtx(*([0.0] * 9))
    if column is None:
        column = abs(matrix[2]) > 0.5
    if not all(math.isclose(max(map(abs, matrix[i:i+3])), 1, abs_tol=1e-10) for i in (0, 3, 6)):
        raise ToolError(f"Barra {number}: se requieren ejes locales paralelos a los globales.")
    if (column and abs(matrix[2]) < 0.99999) or (not column and matrix[8] < 0.99999):
        raise ToolError(f"Barra {number}: requiere columna vertical o viga horizontal con z local hacia arriba.")
    return bar, b, h, matrix


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_check_capacity_shear", title="Cortante por capacidad ACI 318-19", annotations=READ_ONLY)
    async def robot_check_capacity_shear(
        bar: Id,
        cases: Cases,
        fc_mpa: Fc,
        fy_mpa: Fy,
        fyt_mpa: Fy,
        cover_cm: Annotated[float, Field(gt=0, allow_inf_nan=False, description="Hasta el centro de las barras longitudinales.")],
        start_face_cm: Face,
        end_face_cm: Face,
        reinforcement: BeamSpan | ColumnSteel,
        phi_shear: Annotated[Literal[0.60, 0.75], Field(description="Factor de cortante aplicable según ACI §21.2.")],
    ) -> dict[str, Any]:
        """ACI 318-19 §§18.6.5 y 18.7.6. Una barra completa de pórtico especial, combinaciones ULS con ambos sentidos.
        Viga: start y end con top_cm2 y bottom_cm2 colocados, y wu_kn_m uniforme mayorada.
        Columna: total_cm2 y bars_per_face en perímetro simétrico. Usa Vc=0 por precaución.
        Evalúa las caras, sin acreditar el límite opcional por vigas en columnas. No verifica confinamiento.
        """
        def work(s: Session) -> dict[str, Any]:
            res, status = _results(s)
            combos = _uls(s, cases)
            column = isinstance(reinforcement, ColumnSteel)
            cover = cover_cm * 10
            member, b, h, _ = _member(s, bar, cover, column)
            length = member.Length * 1000
            clear = length - (start_face_cm + end_face_cm) * 10
            if clear <= 0 or (not column and clear < 4 * (h - cover)):
                raise ToolError("Luz libre inválida. En vigas se requiere ln ≥ 4d (§18.6.2.1).")
            positions = (start_face_cm * 10 / length, 1 - end_face_cm * 10 / length)
            _check_budget(2, len(combos), "caras")
            forces = res.Bars.Forces
            ends = [[forces.Value(bar, c["number"], x) for c in combos] for x in positions]
            loads = [[f.FX for f in end] for end in ends]
            out = {"results_status": status, "bar": bar, "cases": combos, "clear_m": num(clear / 1000),
                   "probable_fy_mpa": 1.25 * fy_mpa, "b_cm": b / 10, "h_cm": h / 10,
                   "reinforcement": reinforcement.model_dump(), "cover_cm": cover_cm,
                   "fc_mpa": fc_mpa, "fy_mpa": fy_mpa, "fyt_mpa": fyt_mpa, "face_x": positions}
            if isinstance(reinforcement, BeamSpan):
                if max(abs(p) for end in loads for p in end) > 0.1 * fc_mpa * b * h:
                    raise ToolError("Axial de viga fuera del alcance de flexión simple.")
                start, end = [beam_moments(b, h, cover, steel, fc_mpa, 1.25 * fy_mpa)
                              for steel in (reinforcement.start, reinforcement.end)]
                plus, minus = (start[0] + end[1]) / clear, (start[1] + end[0]) / clear
                gravity = reinforcement.wu_kn_m * clear / 2
                out.update(kind="BEAM", gravity_kn=num(gravity / 1000), mpr_knm={
                    key: {"top": num(m[0] / 1e6), "bottom": num(m[1] / 1e6)}
                    for key, m in (("start", start), ("end", end))})
                for key, sign, forces_at_face in zip(("start", "end"), (1, -1), ends):
                    signed = (plus + sign * gravity, -minus + sign * gravity)
                    vu, case = max((abs(f.FZ), combo["number"]) for f, combo in zip(forces_at_face, combos))
                    out[key] = _shear(max(map(abs, signed)), vu, b, h - cover, fc_mpa, fyt_mpa, phi_shear)
                    out[key]["signed_kn"] = [num(v / 1000) for v in signed]
                    out[key]["vu_case"] = case
            else:
                out.update(kind="COLUMN", rho_g=num(reinforcement.total_cm2 * 100 / (b * h)),
                           pu_ranges_kn=[[num(min(p)/1000), num(max(p)/1000)] for p in loads])
                for axis, width, depth in (("FZ", b, h), ("FY", h, b)):
                    curve = _column_curve(width, depth, cover, reinforcement, fc_mpa, 1.25 * fy_mpa)
                    peaks = [max_probable(curve, p) for p in loads]
                    ve = sum(m for m, _ in peaks) / clear
                    vu, case = max((abs(getattr(f, axis)), combo["number"])
                                   for end in ends for f, combo in zip(end, combos))
                    result = _shear(ve, vu, width, depth - cover, fc_mpa, fyt_mpa, phi_shear)
                    result["vu_case"] = case
                    result["ends"] = [{"mpr_knm": num(m / 1e6), "pu_kn": num(p / 1000)} for m, p in peaks]
                    out[axis] = result
            return out

        return await on_robot(work)

    @mcp.tool(name="robot_check_strong_column_weak_beam", title="Columna fuerte–viga débil", annotations=READ_ONLY)
    async def robot_check_strong_column_weak_beam(
        node: Id,
        cases: Cases,
        fc_mpa: Fc,
        fy_mpa: Fy,
        beams: Annotated[list[BeamEnd], Field(min_length=1, max_length=4)],
        columns: Annotated[list[ColumnEnd], Field(min_length=1, max_length=2)],
    ) -> dict[str, Any]:
        """ACI 318-19 §18.7.3.2, ΣMnc ≥ 1.2·ΣMnb en cada plano y sentido. Secciones rectangulares.
        Indica el armado real de todas las barras del nudo, incluido el acero de losa efectivo en tracción.
        En cada columna face_cm mide del nudo a su cara crítica. Incluye las ULS sísmicas de ambos signos.
        Toma la menor resistencia de cada columna entre las ULS indicadas. No aplica excepciones de cubierta.
        """
        def work(s: Session) -> dict[str, Any]:
            res, status = _results(s)
            combos = _uls(s, cases)
            if not s.structure.Nodes.Exist(node):
                raise ToolError(f"No existe el nudo {node}.")
            connected = s.structure.Nodes.GetConnectedBars(str(node))
            ids = {int(connected.Get(i)) for i in range(1, connected.Count + 1)}
            supplied = [end.bar for end in [*beams, *columns]]
            if not ids or set(supplied) != ids or len(supplied) != len(ids):
                raise ToolError(f"Incluye una vez cada barra conectada al nudo {node}: {sorted(ids)}. Revisa robot_list_bars.")
            _check_budget(len(columns), len(combos), "columnas")
            planes: dict[str, list] = {}
            sides = set()
            for beam in beams:
                bar, b, h, m = _member(s, beam.bar, beam.cover_cm * 10, False)
                axis = "X" if abs(m[0]) > 0.5 else "Y"
                side = (m[0] if axis == "X" else m[1]) * (1 if bar.StartNode == node else -1)
                side = 1 if side > 0 else -1
                if (axis, side) in sides or node not in (bar.StartNode, bar.EndNode):
                    raise ToolError("Se requiere una sola viga por lado con extremo en el nudo.")
                sides.add((axis, side))
                top, bottom = beam_moments(b, h, beam.cover_cm * 10, beam, fc_mpa, fy_mpa)
                planes.setdefault(axis, []).append((beam.bar, side, top, bottom))

            strengths = {axis: [] for axis in planes}
            forces = res.Bars.Forces
            for col in columns:
                cover = col.cover_cm * 10
                bar, b, h, m = _member(s, col.bar, cover, True)
                side = 1 if m[2] * (1 if bar.StartNode == node else -1) > 0 else -1
                if ("Z", side) in sides or node not in (bar.StartNode, bar.EndNode):
                    raise ToolError("Se requiere una sola columna por lado con extremo en el nudo.")
                sides.add(("Z", side))
                offset = col.face_cm / (100 * bar.Length)
                if offset >= 1:
                    raise ToolError(f"Revisa face_cm de la columna {col.bar}.")
                x = offset if bar.StartNode == node else 1 - offset
                loads = [(forces.Value(col.bar, c["number"], x).FX, c["number"]) for c in combos]
                for axis in planes:
                    along_z = abs(m[6 if axis == "X" else 7]) > 0.5
                    width, depth = (b, h) if along_z else (h, b)
                    curve = _column_curve(width, depth, cover, col, fc_mpa, fy_mpa)
                    mn, pu, case = min((_capacity(curve, p), p, n) for p, n in loads)
                    strengths[axis].append({"bar": col.bar, "x": num(x), "case": case, "pu_kn": num(pu / 1000),
                                            "local_moment": "MY" if along_z else "MZ", "mnc_knm": mn / 1e6})

            checks = []
            for axis, members in planes.items():
                mc = sum(c["mnc_knm"] for c in strengths[axis])
                for sense in (1, -1):
                    contributions = [{"bar": n, "tension": "top" if side == sense else "bottom",
                                      "mnb_knm": (top if side == sense else bottom) / 1e6}
                                     for n, side, top, bottom in members]
                    mb = sum(c["mnb_knm"] for c in contributions)
                    checks.append({"axis": axis, "top_on_side": sense, "beams": contributions,
                                   "columns": strengths[axis], "sum_mnc_knm": num(mc), "sum_mnb_knm": num(mb),
                                   "required_knm": num(1.2 * mb), "ratio": num(mc / mb), "passes": mc >= 1.2 * mb})
            return {"results_status": status, "node": node, "cases": combos, "fc_mpa": fc_mpa, "fy_mpa": fy_mpa,
                    "reinforcement": [end.model_dump() for end in [*beams, *columns]],
                    "checks": checks, "passes": all(c["passes"] for c in checks)}

        return await on_robot(work)
