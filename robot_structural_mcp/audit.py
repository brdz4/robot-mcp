"""Auditoría de pórticos con barras rectas. No altera el modelo."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from .robot_com import Session, enum_name, generated_records, num, on_robot, page, section_item
from .schema import READ_ONLY, Limit, Offset


def overlap(a, b, c, d, tol: float) -> bool:
    length = math.dist(a, b)
    if length <= tol:
        return False
    axis = [(y - x) / length for x, y in zip(a, b)]
    projections = []
    for point in (c, d):
        t = sum((v - x) * u for v, x, u in zip(point, a, axis))
        if math.dist(point, [x + t * u for x, u in zip(a, axis)]) > tol:
            return False
        projections.append(t)
    return min(max(projections), length) - max(min(projections), 0) > tol


def register(mcp: MCPServer, load_values: dict) -> None:
    @mcp.tool(name="robot_audit_model", title="Auditar geometría, propiedades, cargas y equilibrio", annotations=READ_ONLY)
    async def robot_audit_model(
        tolerance_mm: Annotated[float, Field(gt=0, le=10)] = 1.,
        limit: Limit = 100, offset: Offset = 0,
    ) -> dict[str, Any]:
        """Audita pórticos de barras rectas. Busca coincidencias, componentes sin apoyo, solapes,
        giros, offsets, secciones y materiales, reducción declarada y registros de carga idénticos.
        Con resultados vigentes compara fuerzas y momentos globales de casos estáticos lineales.
        Los avisos requieren revisión: la conectividad no incluye paneles ni vínculos."""
        def work(s: Session) -> dict[str, Any]:
            st, om, tol = s.structure, s.om, tolerance_mm / 1000
            lt = om.IRobotLabelType
            nodes, bars = st.Nodes.GetUserNodes(), st.Bars.GetAll()
            if nodes.Count + bars.Count > 5000:
                raise ToolError("El límite de auditoría es 5000 nudos y barras en total.")
            counts, items = Counter(), []
            total = 0

            def report(code, **data):
                nonlocal total
                if offset <= total < offset + limit:
                    items.append(dict(code=code, **data))
                total += 1
                counts[code] += 1

            points, supports, graph = {}, set(), defaultdict(set)
            for i in range(1, nodes.Count + 1):
                node = om.IRobotNode(nodes.Get(i))
                points[node.Number] = (node.X, node.Y, node.Z)
                if node.HasLabel(lt.I_LT_SUPPORT):
                    supports.add(node.Number)
            ordered = sorted(points, key=points.get)
            for i, n in enumerate(ordered):
                for m in ordered[i + 1:]:
                    if points[m][0] - points[n][0] > tol:
                        break
                    if math.dist(points[n], points[m]) <= tol:
                        report("duplicate_nodes", nodes=[n, m])
            sections, segments = {}, []
            for i in range(1, bars.Count + 1):
                bar = om.IRobotBar(bars.Get(i))
                n, u, v = bar.Number, bar.StartNode, bar.EndNode
                if bar.InactiveBar or bar.IsSuperBar or u not in points or v not in points:
                    report("bar_skipped", bar=n)
                    continue
                graph[u].add(v)
                graph[v].add(u)
                a, b = points[u], points[v]
                if math.dist(a, b) <= tol:
                    report("short_bar", bar=n)
                    continue
                segments.append((min(a[0], b[0]), max(a[0], b[0]), n, a, b))
                if bar.HasLabel(lt.I_LT_BAR_OFFSET):
                    offset_label = bar.GetLabel(lt.I_LT_BAR_OFFSET)
                    data = om.IRobotBarOffsetData(offset_label.Data)
                    report("offset", bar=n, label=str(offset_label.Name), system=enum_name(data.CoordinateSystem),
                           start_m=[data.Start.UX, data.Start.UY, data.Start.UZ],
                           end_m=[data.End.UX, data.End.UY, data.End.UZ])
                if abs(bar.Gamma) > 1e-6 or bar.ReversedSection or (a[2] > b[2] and math.dist(a[:2], b[:2]) <= tol):
                    report("local_axes", bar=n, gamma=bar.Gamma, axes=list(bar.GetLocalMtx(*([0.] * 9))))
                if not bar.HasLabel(lt.I_LT_BAR_SECTION):
                    report("missing_section", bar=n)
                    continue
                name = str(bar.GetLabelName(lt.I_LT_BAR_SECTION))
                if name not in sections:
                    section = sections[name] = section_item(s, bar.GetLabel(lt.I_LT_BAR_SECTION))
                    if section["area_cm2"] <= 0:
                        report("invalid_section", section=name)
                    reduction = section.get("inertia_reduction", {})
                    if section["is_concrete"] and any(not 0 < reduction.get(k, 1) < 1 for k in ("iy", "iz")):
                        report("check_cracked_inertia", section=name, reduction=reduction)
                section = sections[name]
                mat = str(bar.GetLabelName(lt.I_LT_BAR_MATERIAL)) if bar.HasLabel(lt.I_LT_BAR_MATERIAL) else None
                if not (mat or section["material"]) or (mat and section["material"] and mat != section["material"]):
                    report("material", bar=n, material=mat, section_material=section["material"])
                if ((section["shape"] == "CONCR_COL_R" and abs(a[2] - b[2]) <= tol)
                        or (section["shape"] == "CONCR_BEAM_RECT" and math.dist(a[:2], b[:2]) <= tol)):
                    report("section_orientation", bar=n, section=name)
            segments.sort()
            for i, (_, end, n, a, b) in enumerate(segments):
                for start, _, m, c, d in segments[i + 1:]:
                    if start > end + tol:
                        break
                    if overlap(a, b, c, d, tol):
                        report("overlap", bars=[n, m])
            pending = set(points)
            while pending:
                n = min(pending)
                pending.remove(n)
                component, stack = {n}, [n]
                while stack:
                    for other in graph[stack.pop()] & pending:
                        pending.remove(other)
                        component.add(other)
                        stack.append(other)
                if not graph[n]:
                    report("isolated_node", node=n)
                elif not component & supports:
                    report("unsupported_component", nodes=sorted(component)[:30], count=len(component))
            status = enum_name(st.Results.Status)
            cases, skipped, balanced = st.Cases.GetAll(), set(), 0
            for i in range(1, cases.Count + 1):
                case = om.IRobotCase(cases.Get(i))
                if enum_name(case.AnalizeType) != "STATIC_LINEAR":
                    continue
                records = om.IRobotSimpleCase(case).Records
                generated, seen = generated_records(om, records), {}
                for j in range(1, records.Count + 1):
                    if j in generated:
                        continue
                    rec = records.Get(j)
                    kind = enum_name(rec.Type)
                    if kind not in ("NODE_FORCE", "BAR_UNIFORM", "UNIFORM", "DEAD", "BAR_DEAD", "BAR_FORCE_CONCENTRATED"):
                        skipped.add(kind)
                        continue
                    enum = getattr(om, load_values[kind][0])
                    values = tuple(rec.GetValue(int(getattr(enum, k))) for k in dir(enum) if k.startswith("I_"))
                    key = (kind, str(rec.Objects.ToText()), values)
                    if key in seen:
                        report("duplicate_load", case=case.Number, records=[seen[key], j])
                    seen[key] = j
                if status == "AVAILABLE":
                    reactions = st.Results.Nodes.Reactions
                    r, f = reactions.Sum(case.Number), reactions.SumForce(case.Number)
                    balanced += 1
                    residual = {}
                    for key in ("FX", "FY", "FZ", "MX", "MY", "MZ"):
                        x, y = getattr(r, key), getattr(f, key)
                        if abs(x + y) > max(1., .001 * max(abs(x), abs(y))):
                            residual[key] = num((x + y) / 1000)
                    if residual:
                        report("imbalance", case=case.Number, residual_kn_knm=residual)
            return dict(page(total, offset, limit, items), counts=dict(counts), nodes=nodes.Count, bars=bars.Count,
                        results_status=status, equilibrium_cases_checked=balanced, skipped_load_types=sorted(skipped),
                        scope="Solo barras y apoyos nodales. La reducción declarada no demuestra la rigidez de cálculo.")
        return await on_robot(work)
