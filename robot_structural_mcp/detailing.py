"""Pórticos especiales de hormigón normal, acero longitudinal grado 420 sin recubrimiento epóxico."""
from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from .capacity import BeamEnd, Face, Fc, Fy, Id, _Input, _member, _uls, beam_moments
from .results import _check_budget, _results
from .robot_com import Session, num, on_robot
from .schema import READ_ONLY, Cases

Mm = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Diameter = Annotated[float, Field(ge=10, le=36)]
Axis = Literal["X", "Y"]


class Hoops(_Input):
    db_min_mm: Diameter
    tie_mm: Mm
    spacing_mm: Mm
    outside_mm: Mm
    length_mm: Mm = Field(description="Longitud confinada disponible en cada extremo. Usa la menor.")
    first_mm: Mm
    lateral_support: bool = Field(description="Confirma soporte lateral y amarres según ACI y NEC.")


class BeamHoops(Hoops):
    d_mm: Mm
    hx_mm: Mm = Field(description="Separación máxima entre barras flexionales lateralmente soportadas.")
    side_spacing_mm: Mm | None = Field(default=None, description="Refuerzo longitudinal lateral si h ≥ 800 mm.")


class ColumnHoops(Hoops):
    db_max_mm: Diameter
    cover_mm: Mm = Field(description="Recubrimiento hasta el exterior del estribo, igual en las cuatro caras.")
    legs_y: int = Field(ge=2, description="Ramas paralelas al eje local y.")
    legs_z: int = Field(ge=2, description="Ramas paralelas al eje local z.")
    hx_mm: Mm
    perimeter_bars: int = Field(ge=4)
    supported_bars: int = Field(ge=4)
    fyt_mpa: Fy
    joint_spacing_mm: Mm | None = Field(default=None, description="Mismas ramas dentro del nudo, sin reducción de Ash.")


class Hook90(_Input):
    projection_mm: Mm = Field(description="Desde la cara del nudo a la tangente exterior del doblez.")
    outside_radius_mm: Mm
    tail_mm: Mm
    far_core_mm: Mm = Field(description="Distancia desde la cara de entrada a la cara opuesta del núcleo confinado.")
    bent_in_core: bool = Field(description="Gancho dentro del núcleo confinado y doblado hacia el interior.")


class JointShear(_Input):
    axis: Axis
    top_positive_kn: float
    top_negative_kn: float
    transverse_detail: bool = Field(description="Confirma extensión y armado de ambas vigas transversales según §15.2.8.")


def confinement(b: float, h: float, clear: float, fc: float, pu: float, hoops: BeamHoops | ColumnHoops) -> dict:
    """Longitudes en mm y Pu en N. Estribos rectangulares de un mismo diámetro."""
    t = hoops
    if clear <= 0:
        raise ToolError("Las distancias de cara no dejan luz libre.")
    checks = {"lateral_support": t.lateral_support}
    out = {}
    if isinstance(t, BeamHoops):
        if t.d_mm >= h or clear < 4 * t.d_mm:
            raise ToolError("Revisa d y la luz libre de la viga (§18.6.2.1).")
        length = 2 * h
        spacing = min(t.d_mm / 4, 6 * t.db_min_mm, 150)
        outside = t.d_mm / 2
        first = 50
        checks["tie_diameter"] = t.tie_mm >= 10
        checks["hx"] = t.hx_mm <= 350
        checks["side_bars"] = h < 800 or (t.side_spacing_mm is not None and t.side_spacing_mm <= 350)
    else:
        by, bz = b - 2 * t.cover_mm, h - 2 * t.cover_mm
        if (min(by, bz) <= 2 * (t.tie_mm + t.db_max_mm) or t.supported_bars > t.perimeter_bars
                or t.db_min_mm > t.db_max_mm):
            raise ToolError("Revisa núcleo, diámetros y número de barras soportadas.")
        length = max(b, h, clear / 6, 450)
        so = max(100, min(150, 100 + (350 - t.hx_mm) / 3))
        # NEC-SE-HM §4.3.4 añade el tope de 100 mm en lo.
        spacing = min(min(b, h) / 4, 6 * t.db_min_mm, so, 100)
        first = t.spacing_mm / 2
        outside = min(6 * t.db_min_mm, 150)
        ag, ach = b * h, by * bz
        high = pu > 0.3 * ag * fc or fc > 70
        hx_max = 200 if high else 350
        checks["hx"] = t.hx_mm <= hx_max
        checks["all_supported_if_required"] = not high or t.supported_bars == t.perimeter_bars
        checks["tie_diameter"] = t.tie_mm >= (13 if t.db_max_mm > 32 else 10)
        ratios = {"a": 0.3 * (ag / ach - 1) * fc / t.fyt_mpa, "b": 0.09 * fc / t.fyt_mpa}
        if high:
            kf = max(1, fc / 175 + 0.6)
            kn = t.supported_bars / (t.supported_bars - 2)
            ratios["c"] = 0.2 * kf * kn * max(0, pu) / (t.fyt_mpa * ach)
        out.update(ach_mm2=num(ach), high_demand=high, hx_max_mm=hx_max, ash_ratios=ratios)
        # bc es perpendicular a las ramas que aportan Ash.
        for axis, legs, bc in (("y", t.legs_y, bz), ("z", t.legs_z, by)):
            area = legs * math.pi * t.tie_mm**2 / 4
            required = max(ratios.values()) * bc * t.spacing_mm
            out[axis] = {"bc_mm": bc, "ash_mm2": num(area), "required_mm2": num(required)}
            checks["ash_" + axis] = area >= required
            if t.joint_spacing_mm is not None:
                required_joint = max(ratios.values()) * bc * t.joint_spacing_mm
                out[axis]["joint_required_mm2"] = num(required_joint)
                checks["joint_" + axis] = t.joint_spacing_mm <= spacing and area >= required_joint
    full = 2 * length >= clear
    checks.update(length=t.length_mm >= min(clear / 2, length), spacing=t.spacing_mm <= spacing,
                  first=t.first_mm <= first, outside=full or t.outside_mm <= outside)
    return {**out, "length_min_mm": num(length), "full_length": full, "spacing_max_mm": num(spacing),
            "first_max_mm": num(first), "outside_max_mm": num(outside), "checks": checks, "passes": all(checks.values())}


def anchorage(depth: float, beam_depth: float, db: float, fc: float, hook: Hook90 | None) -> dict:
    if hook is None:
        required = max(20 * db, beam_depth / 2)
        return {"type": "through", "depth_min_mm": required, "passes": depth >= required}
    if not hook.outside_radius_mm < hook.projection_mm < depth or hook.far_core_mm >= depth:
        raise ToolError("La proyección, el radio y el núcleo deben caber dentro del nudo.")
    # Sin reducciones por exceso de acero o confinamiento en compresión (§25.4.9).
    root = min(math.sqrt(fc), 8.3)  # ACI 318-19 §25.4.1.4
    ldh = max(420 * db / (5.4 * root), 8 * db, 150)
    ldc = max(0.24 * 420 * db / root, 0.043 * 420 * db, 200)
    straight = hook.projection_mm - hook.outside_radius_mm
    radius = (4 if db <= 25 else 5) * db
    checks = {"tension": hook.projection_mm >= ldh, "compression": straight >= ldc,
              "radius": hook.outside_radius_mm >= radius, "tail": hook.tail_mm >= 12 * db,
              "far_face": math.isclose(hook.projection_mm, hook.far_core_mm, abs_tol=1e-6),
              "confined": hook.bent_in_core}
    return {"type": "hook_90", "ldh_mm": num(ldh), "ldc_mm": num(ldc), "straight_mm": num(straight),
            "tail_min_mm": 12 * db, "outside_radius_min_mm": radius, "checks": checks, "passes": all(checks.values())}


def _joint(s: Session, node: int):
    if not s.structure.Nodes.Exist(node):
        raise ToolError(f"No existe el nudo {node}.")
    connected = s.structure.Nodes.GetConnectedBars(str(node))
    if not 2 <= connected.Count <= 6:
        raise ToolError("Se requiere un nudo ortogonal con vigas y columnas conectadas por sus extremos.")
    beams, columns = {}, {}
    for i in range(1, connected.Count + 1):
        n = int(connected.Get(i))
        bar, b, h, m = _member(s, n, 0, None)
        if node not in (bar.StartNode, bar.EndNode):
            raise ToolError(f"La barra {n} debe terminar en el nudo.")
        sign = 1 if bar.StartNode == node else -1
        if abs(m[2]) > 0.5:
            side = 1 if m[2] * sign > 0 else -1
            if side in columns:
                raise ToolError("Hay más de una columna en el mismo lado del nudo.")
            columns[side] = (h, b) if abs(m[6]) > 0.5 else (b, h)
        else:
            axis = "X" if abs(m[0]) > 0.5 else "Y"
            side = 1 if sign * (m[0] if axis == "X" else m[1]) > 0 else -1
            if side in beams.setdefault(axis, {}):
                raise ToolError("Hay dos vigas en el mismo lado del nudo.")
            beams[axis][side] = (n, b, h)
    if not beams or len(set(columns.values())) != 1:
        raise ToolError("Se requieren vigas y columnas de sección constante a través del nudo.")
    x, y = next(iter(columns.values()))
    return beams, {"X": x, "Y": y}, len(columns) == 2


def joint_strength(depth: float, width: float, beam_width: float, fc: float,
                   continuous_column: bool, continuous_beam: bool, confined: bool) -> dict:
    # Tabla 18.8.4.3, edición SI. Secciones centradas, hormigón de peso normal.
    effective = min(width, beam_width + depth)
    aj = effective * depth
    gamma = (0.7, 1.0, 1.2, 1.7)[sum((continuous_column, continuous_beam, confined))]
    return {"depth_mm": depth, "effective_width_mm": effective, "aj_mm2": aj, "gamma": gamma,
            "continuous_column": continuous_column, "continuous_beam": continuous_beam,
            "transverse_confinement": confined, "phi": 0.85, "phi_vn_kn": 0.85 * gamma * math.sqrt(fc) * aj / 1000}


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="robot_check_confinement", title="Confinamiento de vigas y columnas", annotations=READ_ONLY)
    async def robot_check_confinement(
        bar: Id, cases: Cases, fc_mpa: Fc, start_face_cm: Face, end_face_cm: Face,
        hoops: BeamHoops | ColumnHoops,
    ) -> dict[str, Any]:
        """ACI 318-19 §§18.6.4, 18.7.5, 18.8.3 y NEC-SE-HM §§4.2.8 y 4.3.4. Grado 420.
        Usa ULS sísmicas y estribos cerrados rectangulares iguales en ambos extremos. Diámetros y
        separaciones en mm. En columnas deriva Pu máxima en las caras y verifica Ash por dirección.
        Para comprobar el núcleo del nudo indica joint_spacing_mm con el mismo armado de columna.
        Solo regiones extremas ordinarias, sin empalmes ni discontinuidades.
        """
        def work(s: Session) -> dict:
            res, status = _results(s)
            combos = _uls(s, cases)
            column = isinstance(hoops, ColumnHoops)
            member, b, h, _ = _member(s, bar, 0, column)
            length = member.Length * 1000
            clear = length - 10 * (start_face_cm + end_face_cm)
            if clear <= 0:
                raise ToolError("Luz libre no positiva.")
            _check_budget(2, len(combos), "caras")
            forces = res.Bars.Forces
            faces = (10 * start_face_cm / length, 1 - 10 * end_face_cm / length)
            pu, case, x = max((forces.Value(bar, c["number"], x).FX, c["number"], x) for c in combos for x in faces)
            if not column and pu > 0.1 * b * h * fc_mpa:
                raise ToolError("Compresión fuera del alcance de viga de pórtico especial.")
            return {"bar": bar, "results_status": status, "clear_mm": num(clear), "b_mm": b, "h_mm": h,
                    "max_pu_kn": num(pu / 1000), "case": case, "x": num(x), "fc_mpa": fc_mpa,
                    "hoops": hoops.model_dump(), **confinement(b, h, clear, fc_mpa, pu, hoops)}

        return await on_robot(work)

    @mcp.tool(name="robot_check_anchorage", title="Anclaje de barras de viga en el nudo", annotations=READ_ONLY)
    async def robot_check_anchorage(
        node: Id, beam: Id, db_mm: Diameter, fc_mpa: Fc, hook: Hook90 | None = None,
    ) -> dict[str, Any]:
        """ACI 318-19 §§18.8.2, 18.8.5, 25.4.9 y NEC-SE-HM §4.2.7. Hormigón normal y acero 420 sin epoxi.
        Sin hook verifica una barra continua recta que atraviesa el nudo hacia una viga opuesta.
        Para terminación indica gancho estándar de 90° con dimensiones medidas en mm. Verifica
        tracción y la porción recta en compresión. Repite por diámetro y detalle."""
        def work(s: Session) -> dict:
            planes, dims, _ = _joint(s, node)
            for axis, members in planes.items():
                if beam not in [n for n, _, _ in members.values()]:
                    continue
                if hook is None and len(members) != 2:
                    raise ToolError("Sin viga opuesta se requiere el detalle del gancho de 90°.")
                h = max(h for _, _, h in members.values())
                return {"node": node, "beam": beam, "axis": axis, "depth_mm": dims[axis], "beam_depth_mm": h,
                        "db_mm": db_mm, "fc_mpa": fc_mpa, "hook": hook.model_dump() if hook else None,
                        **anchorage(dims[axis], h, db_mm, fc_mpa, hook)}
            raise ToolError(f"La viga {beam} no llega al nudo {node}.")

        return await on_robot(work)

    @mcp.tool(name="robot_check_joint_shear", title="Cortante interno del nudo", annotations=READ_ONLY)
    async def robot_check_joint_shear(
        node: Id, fc_mpa: Fc, beams: Annotated[list[BeamEnd], Field(min_length=1, max_length=4)],
        column_shears: Annotated[list[JointShear], Field(min_length=1, max_length=2)],
    ) -> dict[str, Any]:
        """ACI 318-19 §18.8.4. Nudo monolítico centrado, hormigón normal, fy=420 MPa y vigas sin axial.
        Indica acero real de cada viga, incluido el de losa efectivo. Por eje y sentido aporta Vcol
        compatible con Mpr (kN positivo si se opone a la resultante de las vigas, negativo si se suma).
        top_positive_kn corresponde a tracción superior en el lado positivo del eje, top_negative_kn al opuesto.
        No uses la envolvente elástica como Vcol. Presupone estribos de nudo verificados por separado."""
        def work(s: Session) -> dict:
            planes, dims, continuous = _joint(s, node)
            steel = {beam.bar: beam for beam in beams}
            required = {n for group in planes.values() for n, _, _ in group.values()}
            if len(steel) != len(beams) or set(steel) != required:
                raise ToolError(f"Indica una sola vez el armado de las vigas {sorted(required)}.")
            if len(column_shears) != len(planes) or {v.axis for v in column_shears} != set(planes):
                raise ToolError(f"Indica Vcol para cada plano {sorted(planes)} sin repetir ejes.")
            checks = []
            for shear in column_shears:
                axis = shear.axis
                other = "Y" if axis == "X" else "X"
                group, cross = planes[axis], planes.get(other, {})
                depth = dims[axis]
                if any(h > 2 * depth for _, _, h in group.values()):
                    raise ToolError("La viga supera el doble del canto de la columna. Revisa §15.2.5.")
                confined = shear.transverse_detail and len(cross) == 2 and all(b >= 0.75 * depth for _, b, _ in cross.values())
                strength = joint_strength(depth, dims[other], min(b for _, b, _ in group.values()),
                                          fc_mpa, continuous, len(group) == 2, confined)
                moments = {}
                for n, b, h in group.values():
                    cover = 10 * steel[n].cover_cm
                    if 2 * cover >= min(b, h):
                        raise ToolError(f"Revisa cover_cm en la viga {n}.")
                    moments[n] = beam_moments(b, h, cover, steel[n], fc_mpa, 525)
                for sense, vcol in ((1, shear.top_positive_kn), (-1, shear.top_negative_kn)):
                    parts = []
                    for side, (n, _, _) in group.items():
                        top = side == sense
                        area = steel[n].top_cm2 if top else steel[n].bottom_cm2
                        parts.append({"bar": n, "tension": "top" if top else "bottom", "force_kn": 1.25 * 420 * area / 10,
                                      "mpr_knm": num(moments[n][0 if top else 1] / 1e6)})
                    vu = abs(sum(p["force_kn"] for p in parts) - vcol)
                    checks.append({**strength, "axis": axis, "top_on_side": sense, "beams": parts, "vcol_kn": vcol,
                                   "vu_kn": num(vu), "ratio": num(vu / strength["phi_vn_kn"]),
                                   "passes": vu <= strength["phi_vn_kn"]})
            return {"node": node, "fc_mpa": fc_mpa, "fy_mpa": 420, "beams": [b.model_dump() for b in beams],
                    "column_shears": [v.model_dump() for v in column_shears], "checks": checks,
                    "passes": all(row["passes"] for row in checks)}

        return await on_robot(work)
