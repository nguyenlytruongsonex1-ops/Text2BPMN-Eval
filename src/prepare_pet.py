from __future__ import annotations

import argparse
import json
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from src.config_loader import PROJECT_ROOT, sha256_file

PET_RELATIONS_RAW_URL = (
    "https://raw.githubusercontent.com/patriziobellan86/PETv1.1/main/PETv1.1-relations.json"
)
PET_ENTITIES_RAW_URL = (
    "https://raw.githubusercontent.com/patriziobellan86/PETv1.1/main/PETv1.1-entities.jsonl"
)


def _download_file(url: str, dest: Path, timeout: int = 60) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Text2BPMN-Eval-Reproducibility/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        dest.write_bytes(resp.read())


def _detokenize(tokens: List[str]) -> str:
    """Reconstruct natural English punctuation spacing from PET word tokens."""
    no_space_before = {
        ".", ",", ";", ":", "!", "?", ")", "]", "}", "%",
        "'s", "n't", "'re", "'ve", "'ll", "'m", "'d",
    }
    no_space_after = {"(", "[", "{", "$"}
    out: List[str] = []
    for tok in tokens:
        t = str(tok)
        if not out:
            out.append(t)
        elif t in no_space_before or out[-1] in no_space_after:
            out[-1] = out[-1] + t
        else:
            out.append(t)
    return " ".join(out)


def _extract_spans(
    tokens: List[str],
    token_ids: List[int],
    sentence_ids: List[int],
    ner_tags: List[str],
) -> List[Dict[str, Any]]:
    spans: List[Dict[str, Any]] = []
    cur_type = None
    cur_tokens: List[str] = []
    cur_head_sent = -1
    cur_head_tok = -1

    def flush() -> None:
        nonlocal cur_type, cur_tokens, cur_head_sent, cur_head_tok
        if cur_type and cur_tokens:
            spans.append(
                {
                    "type": cur_type,
                    "text": _detokenize(cur_tokens),
                    "head_sentence_id": cur_head_sent,
                    "head_word_id": cur_head_tok,
                }
            )
        cur_type = None
        cur_tokens = []
        cur_head_sent = -1
        cur_head_tok = -1

    for tok, tid, sid, tag in zip(tokens, token_ids, sentence_ids, ner_tags):
        if tag.startswith("B-"):
            flush()
            cur_type = tag[2:]
            cur_tokens = [tok]
            cur_head_sent = int(sid)
            cur_head_tok = int(tid)
        elif tag.startswith("I-") and cur_type == tag[2:]:
            cur_tokens.append(tok)
        else:
            flush()
    flush()
    return spans


def _has_directed_cycle(edges: List[Tuple[Tuple[int, int], Tuple[int, int]]]) -> bool:
    adj: Dict[Tuple[int, int], List[Tuple[int, int]]] = defaultdict(list)
    nodes: Set[Tuple[int, int]] = set()
    for u, v in edges:
        adj[u].append(v)
        nodes.add(u)
        nodes.add(v)

    state: Dict[Tuple[int, int], int] = {}  # 0=unvisited, 1=visiting, 2=done

    def dfs(node: Tuple[int, int]) -> bool:
        state[node] = 1
        for nxt in adj.get(node, []):
            st = state.get(nxt, 0)
            if st == 1:
                return True
            if st == 0 and dfs(nxt):
                return True
        state[node] = 2
        return False

    for n in nodes:
        if state.get(n, 0) == 0 and dfs(n):
            return True
    return False


def _count_merged_gateways(
    spans: List[Dict[str, Any]],
    relations: List[Dict[str, Any]],
) -> Dict[str, int]:
    """Merge PET gateway mentions linked by 'same gateway' relations using Union-Find."""
    gw_nodes: Dict[Tuple[int, int], str] = {
        (sp["head_sentence_id"], sp["head_word_id"]): sp["type"]
        for sp in spans
        if sp["type"] in ("XOR Gateway", "AND Gateway")
    }
    parent: Dict[Tuple[int, int], Tuple[int, int]] = {n: n for n in gw_nodes}

    def find(x: Tuple[int, int]) -> Tuple[int, int]:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    sg_edges = 0
    for rel in relations:
        if str(rel.get("relation-type") or "") == "same gateway":
            u = (int(rel["source-head-sentence-ID"]), int(rel["source-head-word-ID"]))
            v = (int(rel["target-head-sentence-ID"]), int(rel["target-head-word-ID"]))
            if u in gw_nodes and v in gw_nodes:
                ru, rv = find(u), find(v)
                if ru != rv:
                    parent[ru] = rv
                sg_edges += 1

    comps: Dict[Tuple[int, int], Set[str]] = defaultdict(set)
    for node, gtype in gw_nodes.items():
        comps[find(node)].add(gtype)

    return {
        "merged_total": len(comps),
        "merged_xor": sum(1 for ts in comps.values() if "XOR Gateway" in ts),
        "merged_and": sum(1 for ts in comps.values() if "AND Gateway" in ts),
        "same_gateway_edges": sg_edges,
    }


def _normalize_pet_doc(raw_doc: Dict[str, Any]) -> Dict[str, Any]:
    doc_name = str(raw_doc["document name"])
    tokens = raw_doc["tokens"]
    token_ids = raw_doc["tokens-IDs"]
    sentence_ids = raw_doc["sentence-IDs"]
    ner_tags = raw_doc["ner_tags"]
    relations = raw_doc.get("relations") or []

    full_text = _detokenize(tokens)
    spans = _extract_spans(tokens, token_ids, sentence_ids, ner_tags)

    # Index spans by (head_sentence_id, head_word_id) for readable relation triples
    span_by_head: Dict[Tuple[int, int], Dict[str, Any]] = {
        (sp["head_sentence_id"], sp["head_word_id"]): sp for sp in spans
    }

    entity_counts = Counter(sp["type"] for sp in spans)
    activities = [sp["text"] for sp in spans if sp["type"] == "Activity"]
    actors = [sp["text"] for sp in spans if sp["type"] == "Actor"]
    xor_gateways = [sp["text"] for sp in spans if sp["type"] == "XOR Gateway"]
    and_gateways = [sp["text"] for sp in spans if sp["type"] == "AND Gateway"]
    conditions = [sp["text"] for sp in spans if sp["type"] == "Condition Specification"]

    flow_edges: List[Tuple[Tuple[int, int], Tuple[int, int]]] = []
    flow_triples: List[Dict[str, str]] = []
    actor_performers: List[Dict[str, str]] = []
    rel_counts = Counter()

    for rel in relations:
        rtype = str(rel.get("relation-type") or "")
        rel_counts[rtype] += 1
        src_key = (int(rel["source-head-sentence-ID"]), int(rel["source-head-word-ID"]))
        tgt_key = (int(rel["target-head-sentence-ID"]), int(rel["target-head-word-ID"]))
        src_sp = span_by_head.get(src_key, {"text": f"{src_key}", "type": "?"})
        tgt_sp = span_by_head.get(tgt_key, {"text": f"{tgt_key}", "type": "?"})

        if rtype == "flow":
            flow_edges.append((src_key, tgt_key))
            flow_triples.append(
                {
                    "from": f"{src_sp['text']} ({src_sp['type']})",
                    "to": f"{tgt_sp['text']} ({tgt_sp['type']})",
                }
            )
        elif rtype == "actor performer":
            actor_performers.append({"activity": src_sp["text"], "actor": tgt_sp["text"]})

    # Detect loops from gold PET directed flow cycles or explicit loop text cues
    # (note: simple textual reverse order like "before B, do A" is not a loop)
    has_flow_cycle = _has_directed_cycle(flow_edges)
    lower_text = full_text.lower()
    loop_cues = ["again", "repeat", "re-submit", "resubmit", "until", "back to", "redo", "retry", "rework", "another time", "loop"]
    has_loop_text_cue = any(cue in lower_text for cue in loop_cues)
    has_loop = has_flow_cycle or has_loop_text_cue

    unique_roles = sorted({a.strip().lower() for a in actors if a.strip()})
    num_sentences = len(set(sentence_ids))

    merged_gw = _count_merged_gateways(spans, relations)

    complexity_features = {
        "F1_text_length_words": len(full_text.split()),
        "F1_text_length_chars": len(full_text),
        "F2_num_activities": len(activities),
        "F3_num_gateways_merged": merged_gw["merged_total"],
        "F3_num_xor_merged": merged_gw["merged_xor"],
        "F3_num_and_merged": merged_gw["merged_and"],
        "F3_same_gateway_relations": merged_gw["same_gateway_edges"],
        "F3_num_gateways_mentions": len(xor_gateways) + len(and_gateways),
        "F3_num_gateways_xor_and": len(xor_gateways) + len(and_gateways),
        "F3_num_xor": len(xor_gateways),
        "F3_num_and": len(and_gateways),
        "F4_num_unique_roles": len(unique_roles),
        "F5_has_loop_cue": has_loop,
        "F5_has_gold_flow_cycle": has_flow_cycle,
        "F5_has_loop_text_cue": has_loop_text_cue,
        "F6_num_flow_relations": len(flow_edges),
    }

    return {
        "process_id": doc_name,
        "dataset": "pilot_pet",
        "text": full_text,
        "num_sentences": num_sentences,
        "reference_annotations": {
            "entity_counts": dict(entity_counts),
            "relation_counts": dict(rel_counts),
            "activities": activities,
            "unique_roles": unique_roles,
            "xor_gateways": xor_gateways,
            "and_gateways": and_gateways,
            "conditions": conditions,
            "actor_performers": actor_performers,
            "flow_relations": flow_triples,
        },
        "complexity_features": complexity_features,
    }


def prepare_pet_dataset(output_dir: Path, force_download: bool = False) -> Path:
    raw_dir = output_dir / "raw"
    rel_file = raw_dir / "PETv1.1-relations.json"
    ent_file = raw_dir / "PETv1.1-entities.jsonl"

    if force_download or not rel_file.exists():
        print(f"Downloading {PET_RELATIONS_RAW_URL} -> {rel_file}")
        _download_file(PET_RELATIONS_RAW_URL, rel_file)
    if force_download or not ent_file.exists():
        print(f"Downloading {PET_ENTITIES_RAW_URL} -> {ent_file}")
        _download_file(PET_ENTITIES_RAW_URL, ent_file)

    raw_docs = json.loads(rel_file.read_text(encoding="utf-8"))
    processed = [_normalize_pet_doc(d) for d in raw_docs]
    processed.sort(key=lambda x: x["process_id"])

    out_jsonl = output_dir / "pet_45_processed.jsonl"
    with out_jsonl.open("w", encoding="utf-8") as f:
        for doc in processed:
            f.write(json.dumps(doc, ensure_ascii=False) + "\n")

    n = len(processed)
    manifest = {
        "dataset": "PET v1.1 (Bellan et al., 2022)",
        "source": "https://github.com/patriziobellan86/PETv1.1",
        "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "num_documents": n,
        "raw_relations_sha256": sha256_file(rel_file),
        "processed_file": str(out_jsonl.relative_to(PROJECT_ROOT)),
        "processed_sha256": sha256_file(out_jsonl),
        "summary_stats": {
            "avg_words_F1": round(sum(d["complexity_features"]["F1_text_length_words"] for d in processed) / n, 2),
            "avg_activities_F2": round(sum(d["complexity_features"]["F2_num_activities"] for d in processed) / n, 2),
            "avg_gateways_F3_merged": round(sum(d["complexity_features"]["F3_num_gateways_merged"] for d in processed) / n, 2),
            "avg_gateways_F3_mentions": round(sum(d["complexity_features"]["F3_num_gateways_mentions"] for d in processed) / n, 2),
            "docs_with_same_gateway": sum(1 for d in processed if d["complexity_features"]["F3_same_gateway_relations"] > 0),
            "avg_unique_roles_F4": round(sum(d["complexity_features"]["F4_num_unique_roles"] for d in processed) / n, 2),
            "avg_flow_relations_F6": round(sum(d["complexity_features"]["F6_num_flow_relations"] for d in processed) / n, 2),
            "docs_with_xor": sum(1 for d in processed if d["complexity_features"]["F3_num_xor"] > 0),
            "docs_with_and": sum(1 for d in processed if d["complexity_features"]["F3_num_and"] > 0),
            "docs_with_loop_signal": sum(1 for d in processed if d["complexity_features"]["F5_has_loop_cue"]),
            "docs_with_gold_cycle": sum(1 for d in processed if d["complexity_features"]["F5_has_gold_flow_cycle"]),
            "docs_multi_role": sum(1 for d in processed if d["complexity_features"]["F4_num_unique_roles"] >= 2),
        },
    }
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Prepared {n} PET v1.1 documents -> {out_jsonl}")
    print(json.dumps(manifest["summary_stats"], indent=2))
    return out_jsonl


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the 45-document PET v1.1 pilot dataset.")
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "data" / "pilot_pet")
    parser.add_argument("--force-download", action="store_true")
    args = parser.parse_args()
    prepare_pet_dataset(args.output_dir, force_download=args.force_download)


if __name__ == "__main__":
    main()
