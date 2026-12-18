from __future__ import annotations

import json
import unittest
import xml.etree.ElementTree as ET

from src.analyze_results import (
    cohen_kappa,
    is_good_ir,
    mcnemar_exact_pvalue,
    quadratic_weighted_kappa,
    spearman_corr,
    wilson_ci_95,
)
from src.ir_to_bpmn import BPMN_NS, ir_to_bpmn_xml
from src.ir_validator import evaluate_code_dimensions
from src.prepare_pet import _count_merged_gateways


SAMPLE_PARALLEL_IR = {
    "process_id": "demo_parallel_01",
    "roles": [
        {"id": "R1", "name": "Cán bộ tiếp nhận", "evidence": "kiểm tra giấy tờ và lệ phí"},
        {"id": "R2", "name": "Người phê duyệt", "evidence": "trước khi phê duyệt"},
    ],
    "activities": [
        {"id": "A1", "name": "Kiểm tra giấy tờ", "role_id": "R1", "evidence": "kiểm tra giấy tờ"},
        {"id": "A2", "name": "Kiểm tra lệ phí", "role_id": "R1", "evidence": "và lệ phí"},
        {"id": "A3", "name": "Phê duyệt", "role_id": "R2", "evidence": "trước khi phê duyệt"},
    ],
    "gateways": [
        {"id": "G1", "type": "AND", "role": "split", "condition": None, "evidence": "song song"},
        {"id": "G2", "type": "AND", "role": "join", "condition": None, "evidence": "trước khi phê duyệt"},
    ],
    "loops": [],
    "sequence_flows": [
        {"from": "START", "to": "G1", "condition": None, "evidence": "Bắt đầu"},
        {"from": "G1", "to": "A1", "condition": None, "evidence": "kiểm tra giấy tờ"},
        {"from": "G1", "to": "A2", "condition": None, "evidence": "lệ phí song song"},
        {"from": "A1", "to": "G2", "condition": None, "evidence": "trước khi phê duyệt"},
        {"from": "A2", "to": "G2", "condition": None, "evidence": "trước khi phê duyệt"},
        {"from": "G2", "to": "A3", "condition": None, "evidence": "phê duyệt"},
        {"from": "A3", "to": "END_1", "condition": None, "evidence": "kết thúc"},
    ],
    "end_events": ["END_1"],
}

SAMPLE_XOR_LOOP_IR = {
    "process_id": "demo_xor_loop_02",
    "roles": [
        {"id": "R1", "name": "Nhân viên", "evidence": "Nhân viên gửi yêu cầu"},
        {"id": "R2", "name": "Quản lý", "evidence": "Quản lý kiểm tra"},
    ],
    "activities": [
        {"id": "A1", "name": "Gửi yêu cầu", "role_id": "R1", "evidence": "Nhân viên gửi yêu cầu"},
        {"id": "A2", "name": "Kiểm tra ngân sách", "role_id": "R2", "evidence": "Quản lý kiểm tra"},
        {"id": "A3", "name": "Chỉnh sửa yêu cầu", "role_id": "R1", "evidence": "chỉnh sửa yêu cầu"},
        {"id": "A4", "name": "Phê duyệt", "role_id": "R2", "evidence": "phê duyệt"},
    ],
    "gateways": [
        {"id": "G1", "type": "XOR", "role": "split", "condition": "Ngân sách hợp lệ?", "evidence": "Nếu hợp lệ"},
    ],
    "loops": [
        {"id": "L1", "entry": "A2", "exit_condition": "Ngân sách hợp lệ", "body": ["A3"], "evidence": "gửi lại để kiểm tra lại"},
    ],
    "sequence_flows": [
        {"from": "START", "to": "A1", "condition": None, "evidence": "gửi yêu cầu"},
        {"from": "A1", "to": "A2", "condition": None, "evidence": "kiểm tra"},
        {"from": "A2", "to": "G1", "condition": None, "evidence": "kiểm tra"},
        {"from": "G1", "to": "A3", "condition": "Không hợp lệ", "evidence": "không hợp lệ"},
        {"from": "A3", "to": "A2", "condition": None, "evidence": "gửi lại"},
        {"from": "G1", "to": "A4", "condition": "Hợp lệ", "evidence": "hợp lệ"},
        {"from": "A4", "to": "END_1", "condition": None, "evidence": "kết thúc"},
    ],
    "end_events": ["END_1"],
}


class TestIRValidation(unittest.TestCase):
    """Tests for deterministic JSON IR checks (Q1 Validity, Q2 Syntactic, Q4 proxies)."""

    def test_valid_parallel_ir_passes_q1_and_q2(self) -> None:
        res = evaluate_code_dimensions(json.dumps(SAMPLE_PARALLEL_IR, ensure_ascii=False))
        self.assertTrue(res["q1_validity"]["passed"], res["q1_validity"]["errors"])
        self.assertTrue(res["q2_syntactic"]["passed"], res["q2_syntactic"]["errors"])
        self.assertEqual(res["q4_pragmatic_proxies"]["num_and_gateways"], 2)

    def test_valid_xor_loop_ir_passes_q1_and_q2(self) -> None:
        res = evaluate_code_dimensions(json.dumps(SAMPLE_XOR_LOOP_IR, ensure_ascii=False))
        self.assertTrue(res["q1_validity"]["passed"], res["q1_validity"]["errors"])
        self.assertTrue(res["q2_syntactic"]["passed"], res["q2_syntactic"]["errors"])
        self.assertEqual(res["q4_pragmatic_proxies"]["num_loops"], 1)

    def test_disconnected_activity_fails_q2(self) -> None:
        broken = json.loads(json.dumps(SAMPLE_PARALLEL_IR))
        broken["activities"].append(
            {"id": "A4", "name": "Bước cô lập", "role_id": None, "evidence": "test"}
        )
        res = evaluate_code_dimensions(json.dumps(broken, ensure_ascii=False))
        self.assertTrue(res["q1_validity"]["passed"])
        self.assertFalse(res["q2_syntactic"]["passed"])
        self.assertIn("A4", res["q2_syntactic"]["isolated_nodes"])

    def test_invalid_reference_fails_q1(self) -> None:
        broken = json.loads(json.dumps(SAMPLE_PARALLEL_IR))
        broken["activities"][0]["role_id"] = "R99"
        res = evaluate_code_dimensions(json.dumps(broken, ensure_ascii=False))
        self.assertFalse(res["q1_validity"]["passed"])
        self.assertFalse(res["q1_validity"]["referential_integrity_ok"])


class TestIRToBPMNTranslation(unittest.TestCase):
    """Standalone unit tests verifying deterministic JSON IR -> BPMN 2.0 XML translation."""

    def test_parallel_and_lanes_export_valid_bpmn_xml(self) -> None:
        xml_str = ir_to_bpmn_xml(SAMPLE_PARALLEL_IR)
        root = ET.fromstring(xml_str)
        self.assertEqual(root.tag, f"{{{BPMN_NS}}}definitions")
        proc = root.find(f"{{{BPMN_NS}}}process")
        self.assertIsNotNone(proc)
        self.assertEqual(len(proc.findall(f"{{{BPMN_NS}}}task")), 3)
        self.assertEqual(len(proc.findall(f"{{{BPMN_NS}}}parallelGateway")), 2)
        self.assertEqual(len(proc.findall(f"{{{BPMN_NS}}}sequenceFlow")), 7)
        lanes = proc.findall(f"{{{BPMN_NS}}}laneSet/{{{BPMN_NS}}}lane")
        self.assertEqual(len(lanes), 2)

    def test_xor_and_loop_conditions_export_valid_bpmn_xml(self) -> None:
        xml_str = ir_to_bpmn_xml(SAMPLE_XOR_LOOP_IR)
        root = ET.fromstring(xml_str)
        proc = root.find(f"{{{BPMN_NS}}}process")
        self.assertIsNotNone(proc)
        self.assertEqual(len(proc.findall(f"{{{BPMN_NS}}}exclusiveGateway")), 1)
        conds = proc.findall(f"{{{BPMN_NS}}}sequenceFlow/{{{BPMN_NS}}}conditionExpression")
        self.assertEqual(len(conds), 2)
        flow_pairs = {
            (fl.attrib["sourceRef"], fl.attrib["targetRef"])
            for fl in proc.findall(f"{{{BPMN_NS}}}sequenceFlow")
        }
        self.assertIn(("A3", "A2"), flow_pairs)  # backward loop edge preserved


class TestStatistics(unittest.TestCase):
    def test_spearman_monotonic(self) -> None:
        rho, pval = spearman_corr([1, 2, 3, 4, 5], [5, 4, 3, 2, 1])
        self.assertEqual(rho, -1.0)
        self.assertEqual(pval, 0.0)

    def test_is_good_ir_enforces_q5_min(self) -> None:
        base = {"q1": True, "q2": True, "q3": 4, "q5": 4, "has_ce": False}
        self.assertTrue(is_good_ir(base, q3_min=4, q5_min=4))
        low_q5 = {**base, "q5": 3}
        self.assertFalse(is_good_ir(low_q5, q3_min=4, q5_min=4))
        with_ce = {**base, "has_ce": True}
        self.assertFalse(is_good_ir(with_ce, q3_min=4, q5_min=4))

    def test_mcnemar_exact_pvalue(self) -> None:
        self.assertAlmostEqual(mcnemar_exact_pvalue(9, 2), 0.0654, places=4)
        self.assertEqual(mcnemar_exact_pvalue(0, 0), 1.0)

    def test_wilson_ci_95(self) -> None:
        lo, hi = wilson_ci_95(15, 45)
        self.assertGreater(lo, 0.20)
        self.assertLess(lo, 0.22)
        self.assertGreater(hi, 0.47)
        self.assertLess(hi, 0.49)
        lo0, hi0 = wilson_ci_95(0, 12)
        self.assertEqual(lo0, 0.0)
        self.assertGreater(hi0, 0.20)

    def test_cohen_and_weighted_kappa(self) -> None:
        self.assertEqual(cohen_kappa([1, 0, 1, 0, 1], [1, 0, 1, 0, 1]), 1.0)
        self.assertEqual(quadratic_weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]), 1.0)
        qwk_close = quadratic_weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 4])
        self.assertIsNotNone(qwk_close)
        self.assertGreater(qwk_close, 0.90)

    def test_same_gateway_merging(self) -> None:
        spans = [
            {"type": "XOR Gateway", "text": "If", "head_sentence_id": 1, "head_word_id": 0},
            {"type": "XOR Gateway", "text": "Otherwise", "head_sentence_id": 2, "head_word_id": 0},
            {"type": "AND Gateway", "text": "Meanwhile", "head_sentence_id": 3, "head_word_id": 0},
        ]
        rels = [
            {
                "relation-type": "same gateway",
                "source-head-sentence-ID": 1,
                "source-head-word-ID": 0,
                "target-head-sentence-ID": 2,
                "target-head-word-ID": 0,
            }
        ]
        res = _count_merged_gateways(spans, rels)
        self.assertEqual(res["merged_total"], 2)
        self.assertEqual(res["merged_xor"], 1)
        self.assertEqual(res["merged_and"], 1)
        self.assertEqual(res["same_gateway_edges"], 1)


if __name__ == "__main__":
    unittest.main()
