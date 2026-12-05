from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Any, Dict, List

BPMN_NS = "http://www.omg.org/spec/BPMN/20100524/MODEL"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"

ET.register_namespace("bpmn", BPMN_NS)
ET.register_namespace("xsi", XSI_NS)


def _q(tag: str) -> str:
    return f"{{{BPMN_NS}}}{tag}"


def ir_to_bpmn_xml(ir: Dict[str, Any]) -> str:
    """Deterministically convert a validated JSON IR dictionary into BPMN 2.0 XML."""
    process_id = str(ir.get("process_id") or "Process_1").replace(" ", "_")

    defs = ET.Element(
        _q("definitions"),
        {
            "id": f"Definitions_{process_id}",
            "targetNamespace": "http://example.org/text2bpmn",
        },
    )
    proc = ET.SubElement(
        defs,
        _q("process"),
        {
            "id": f"Process_{process_id}",
            "isExecutable": "false",
        },
    )

    roles = ir.get("roles") or []
    activities = ir.get("activities") or []
    gateways = ir.get("gateways") or []
    flows = ir.get("sequence_flows") or []
    end_events = ir.get("end_events") or []

    # Optional LaneSet for roles
    if roles:
        lane_set = ET.SubElement(proc, _q("laneSet"), {"id": f"LaneSet_{process_id}"})
        role_to_acts: Dict[str, List[str]] = {str(r.get("id")): [] for r in roles if isinstance(r, dict)}
        for act in activities:
            if isinstance(act, dict) and act.get("role_id") in role_to_acts:
                role_to_acts[str(act["role_id"])].append(str(act.get("id")))
        for role in roles:
            if not isinstance(role, dict):
                continue
            rid = str(role.get("id"))
            lane = ET.SubElement(
                lane_set,
                _q("lane"),
                {"id": f"Lane_{rid}", "name": str(role.get("name") or rid)},
            )
            for aid in role_to_acts.get(rid, []):
                ref = ET.SubElement(lane, _q("flowNodeRef"))
                ref.text = aid

    # Start event
    ET.SubElement(proc, _q("startEvent"), {"id": "START", "name": "Start"})

    # Tasks (activities)
    for act in activities:
        if not isinstance(act, dict):
            continue
        ET.SubElement(
            proc,
            _q("task"),
            {"id": str(act.get("id")), "name": str(act.get("name") or "")},
        )

    # Gateways
    for gw in gateways:
        if not isinstance(gw, dict):
            continue
        gw_type = str(gw.get("type") or "").upper()
        tag = "parallelGateway" if gw_type == "AND" else "exclusiveGateway"
        attrs = {"id": str(gw.get("id"))}
        if gw.get("condition"):
            attrs["name"] = str(gw["condition"])
        ET.SubElement(proc, _q(tag), attrs)

    # End events
    for eid in end_events:
        ET.SubElement(proc, _q("endEvent"), {"id": str(eid), "name": str(eid)})

    # Sequence flows
    for idx, fl in enumerate(flows, start=1):
        if not isinstance(fl, dict):
            continue
        attrs = {
            "id": f"Flow_{idx}",
            "sourceRef": str(fl.get("from") or ""),
            "targetRef": str(fl.get("to") or ""),
        }
        if fl.get("condition"):
            attrs["name"] = str(fl["condition"])
        flow_el = ET.SubElement(proc, _q("sequenceFlow"), attrs)
        if fl.get("condition"):
            cond_el = ET.SubElement(
                flow_el,
                _q("conditionExpression"),
                {f"{{{XSI_NS}}}type": "bpmn:tFormalExpression"},
            )
            cond_el.text = str(fl["condition"])

    xml_str = ET.tostring(defs, encoding="unicode", xml_declaration=True)
    # Re-parse check guarantees well-formed XML
    ET.fromstring(xml_str)
    return xml_str
