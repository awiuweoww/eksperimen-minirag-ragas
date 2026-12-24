#!/usr/bin/env python3
# ==============================================================================
# Script Python: Split Storage Flat Gabungan ke 6 Folder Per-Dokumen
# File         : split_flat_per_dokumen.py
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Membangun ulang 6 folder hasil indexing MiniRAG Flat secara
#                independen per dokumen dari extracted_chunks_checkpoint.jsonl
#                dan vektor BGE-M3 yang sudah ada (tanpa panggil LLM ulang),
#                dengan verifikasi integritas penuh (0 isolat, 100% chunk & VDB).
# Changelog    :
#   - v0.1.0 (22-12-2026): Inisialisasi skrip split & validasi per dokumen.
# ==============================================================================

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from normalisasi_entitas import canonical_name, dedup_graph, is_junk

DOC_METADATA: Dict[str, Dict[str, str]] = {
    "PERMEN_KELAUTAN_PERIKANAN_56_Tahun_2016": {
        "canonical_id": "permen kp nomor 56 tahun 2016",
        "title": "Permen KP Nomor 56 Tahun 2016",
        "description": "Peraturan Menteri Kelautan dan Perikanan Nomor 56 Tahun 2016 tentang Larangan Penangkapan dan/atau Pengeluaran Lobster, Kepiting, dan Rajungan dari Wilayah Negara Republik Indonesia.",
    },
    "PERMEN_KELAUTAN_PERIKANAN_5_Tahun_2005": {
        "canonical_id": "permen kp nomor 5 tahun 2005",
        "title": "Permen KP Nomor 5 Tahun 2005",
        "description": "Peraturan Menteri Kelautan dan Perikanan Nomor 5 Tahun 2005 tentang Persyaratan dan Tata Cara Pengenaan Tarif atas Jenis Penerimaan Negara Bukan Pajak di Bidang Perikanan.",
    },
    "UU_Darurat_12_Tahun_1951": {
        "canonical_id": "uu darurat nomor 12 tahun 1951",
        "title": "UU Darurat Nomor 12 Tahun 1951",
        "description": "Undang-Undang Darurat Nomor 12 Tahun 1951 tentang Mengubah Ordonnantie Tijdelijke Bijzondere Strafbepalingen dan Undang-Undang RI Dahulu Nr 8 Tahun 1948 (Senjata Api dan Bahan Peledak).",
    },
    "UU_Nomor_1_Tahun_2023": {
        "canonical_id": "uu nomor 1 tahun 2023",
        "title": "UU Nomor 1 Tahun 2023",
        "description": "Undang-Undang Republik Indonesia Nomor 1 Tahun 2023 tentang Kitab Undang-Undang Hukum Pidana (KUHP Nasional).",
    },
    "UU_Nomor_31_Tahun_2004": {
        "canonical_id": "uu nomor 31 tahun 2004",
        "title": "UU Nomor 31 Tahun 2004",
        "description": "Undang-Undang Republik Indonesia Nomor 31 Tahun 2004 tentang Perikanan.",
    },
    "UU_Nomor_45_Tahun_2009": {
        "canonical_id": "uu nomor 45 tahun 2009",
        "title": "UU Nomor 45 Tahun 2009",
        "description": "Undang-Undang Republik Indonesia Nomor 45 Tahun 2009 tentang Perubahan atas Undang-Undang Nomor 31 Tahun 2004 tentang Perikanan.",
    },
}


def load_all_chunks(chunking_hasil_dir: Path) -> List[Dict[str, Any]]:
    all_items: List[Dict[str, Any]] = []
    doc_dirs = sorted(
        p for p in chunking_hasil_dir.iterdir() if p.is_dir() and (p / "chunks.json").exists()
    )
    for doc_dir in doc_dirs:
        doc_folder = doc_dir.name
        meta = DOC_METADATA[doc_folder]
        with open(doc_dir / "chunks.json", "r", encoding="utf-8") as f:
            chunks = json.load(f)
        for idx, c in enumerate(chunks):
            raw_cid = c.get("chunk_id") or f"c_{idx+1:04d}"
            all_items.append(
                {
                    "global_chunk_id": f"{doc_folder}__{raw_cid}",
                    "doc_folder": doc_folder,
                    "doc_canonical_id": meta["canonical_id"],
                    "doc_title": meta["title"],
                    "pasal_ref": c.get("pasal_ref") or "Umum",
                    "bab": c.get("bab") or c.get("section") or "",
                    "page": c.get("page", 1),
                    "tokens": c.get("tokens", 0),
                    "content": c.get("content", ""),
                }
            )
    return all_items


def load_checkpoint(ckpt_path: Path) -> Dict[str, Dict[str, Any]]:
    cache: Dict[str, Dict[str, Any]] = {}
    with open(ckpt_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            if row.get("global_chunk_id"):
                cache[row["global_chunk_id"]] = row
    return cache


def embed_via_ollama(texts: List[str], ollama_host: str, embed_model: str = "bge-m3:latest") -> List[List[float]]:
    if not texts:
        return []
    url = f"{ollama_host.rstrip('/')}/api/embed"
    payload = json.dumps({"model": embed_model, "input": texts}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["embeddings"]


def build_doc_storage(
    doc_folder: str,
    doc_chunks: List[Dict[str, Any]],
    cached: Dict[str, Dict[str, Any]],
    global_vdb_entities: Dict[str, Any],
    global_vdb_chunks: Dict[str, Any],
    out_dir: Path,
    base_summary: Dict[str, Any],
    ollama_host: str = "http://a100:11437",
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    meta = DOC_METADATA[doc_folder]
    doc_node_id = meta["canonical_id"]

    graph = nx.Graph()
    graph.add_node(
        doc_node_id,
        entity_name=meta["title"],
        entity_type="dasar_hukum",
        description=meta["description"],
        source_id=f"doc_root:{doc_folder}",
    )

    kv_chunks: Dict[str, Dict[str, Any]] = {}
    node_to_pasal: Dict[str, str] = {}
    doc_ckpt_rows: List[Dict[str, Any]] = []

    for item in doc_chunks:
        gid = item["global_chunk_id"]
        if gid not in cached:
            raise KeyError(f"Chunk {gid} tidak ditemukan di checkpoint!")
        rec = cached[gid]
        doc_ckpt_rows.append(rec)
        pasal_ref = item["pasal_ref"]

        kv_chunks[gid] = {
            "chunk_id": gid,
            "doc_folder": doc_folder,
            "doc_title": item["doc_title"],
            "doc_canonical_id": doc_node_id,
            "bab": item["bab"],
            "pasal": pasal_ref,
            "page": item["page"],
            "tokens": item["tokens"],
            "content": item["content"],
        }

        for ent in rec["entities"]:
            k = ent["name"]
            if is_junk(k):
                continue
            if k not in node_to_pasal:
                node_to_pasal[k] = pasal_ref
            if k not in graph:
                graph.add_node(
                    k,
                    entity_name=ent["name"],
                    entity_type=ent["type"],
                    description=ent["description"],
                    source_id=gid,
                )
            else:
                existing_desc = graph.nodes[k].get("description", "")
                if ent["description"] and ent["description"] not in existing_desc:
                    graph.nodes[k]["description"] = (
                        existing_desc + " <SEP> " + ent["description"]
                    ).strip()
                existing_src = graph.nodes[k].get("source_id", "")
                if gid not in existing_src.split("<SEP>"):
                    graph.nodes[k]["source_id"] = (
                        f"{existing_src}<SEP>{gid}" if existing_src else gid
                    )

        for rel in rec["relationships"]:
            s = rel["src"]
            t = rel["tgt"]
            if is_junk(s) or is_junk(t) or s == t:
                continue
            if s not in graph:
                graph.add_node(s, entity_name=s, entity_type="konsep", description="", source_id=gid)
                if s not in node_to_pasal:
                    node_to_pasal[s] = pasal_ref
            if t not in graph:
                graph.add_node(t, entity_name=t, entity_type="konsep", description="", source_id=gid)
                if t not in node_to_pasal:
                    node_to_pasal[t] = pasal_ref

            if graph.has_edge(s, t):
                graph.edges[s, t]["weight"] = float(graph.edges[s, t].get("weight", 8.0)) + 1.0
            else:
                graph.add_edge(
                    s,
                    t,
                    weight=rel["weight"],
                    description=rel["description"],
                    keywords=rel["keywords"],
                    source_id=gid,
                )

    # Anchoring entitas terisolasi ke pasal / dokumen asalnya
    isolated = [n for n in graph.nodes if graph.degree(n) == 0 and n != doc_node_id]
    for iso_node in isolated:
        pref = node_to_pasal.get(iso_node, "")
        target_parent = doc_node_id
        m_pasal = re.search(r"Pasal\s+\d+[a-zA-Z]?", pref, re.IGNORECASE)
        if m_pasal:
            pasal_name = canonical_name(m_pasal.group(0), default_reg=doc_node_id)
            if pasal_name != iso_node and not is_junk(pasal_name):
                if pasal_name not in graph:
                    graph.add_node(
                        pasal_name,
                        entity_name=pasal_name,
                        entity_type="struktur",
                        description=f"Pasal dalam struktur peraturan {doc_node_id}",
                        source_id="legal_anchoring",
                    )
                if not graph.has_edge(doc_node_id, pasal_name):
                    graph.add_edge(
                        doc_node_id,
                        pasal_name,
                        weight=10.0,
                        description=f"{doc_node_id} memuat ketentuan {pasal_name}",
                        keywords="struktur peraturan",
                        source_id="legal_anchoring",
                    )
                target_parent = pasal_name

        graph.add_edge(
            target_parent,
            iso_node,
            weight=7.0,
            description=f"Ketentuan materi muatan dalam {pref or doc_node_id}",
            keywords="muatan regulasi",
            source_id="flat_anchoring",
        )

    # Deduplikasi graf kanonik
    graph, dedup_info = dedup_graph(graph)
    post_isolated = [n for n in graph.nodes if graph.degree(n) == 0 and n != doc_node_id]
    for iso in post_isolated:
        graph.add_edge(
            doc_node_id,
            iso,
            weight=7.0,
            description="Ketentuan regulasi",
            keywords="muatan regulasi",
            source_id="final_anchoring",
        )

    # Verifikasi 0 isolat
    final_isolated = [n for n in graph.nodes if graph.degree(n) == 0]
    assert len(final_isolated) == 0, f"{doc_folder}: masih ada {len(final_isolated)} node terisolasi!"

    # Susun VDB entities & chunks dari vektor global + embed node anchor baru bila ada
    vdb_entities: Dict[str, Any] = {}
    missing_ent_keys: List[str] = []
    for k in graph.nodes:
        if k in global_vdb_entities:
            vdb_entities[k] = {
                "entity_name": graph.nodes[k].get("entity_name", k),
                "entity_type": graph.nodes[k].get("entity_type", "konsep"),
                "description": graph.nodes[k].get("description", ""),
                "source_id": graph.nodes[k].get("source_id", ""),
                "__vector__": global_vdb_entities[k]["__vector__"],
            }
        else:
            missing_ent_keys.append(k)

    if missing_ent_keys:
        embed_model = base_summary.get("embed_model", "bge-m3:latest")
        texts = [
            f"{graph.nodes[k].get('entity_name', k)}: {graph.nodes[k].get('description', '')}"
            for k in missing_ent_keys
        ]
        new_vecs = embed_via_ollama(texts, ollama_host=ollama_host, embed_model=embed_model)
        for k, vec in zip(missing_ent_keys, new_vecs):
            vdb_entities[k] = {
                "entity_name": graph.nodes[k].get("entity_name", k),
                "entity_type": graph.nodes[k].get("entity_type", "konsep"),
                "description": graph.nodes[k].get("description", ""),
                "source_id": graph.nodes[k].get("source_id", ""),
                "__vector__": vec,
            }
        print(f"  [EMBED] +{len(missing_ent_keys)} anchor node baru di-embed via {ollama_host}")

    vdb_chunks: Dict[str, Any] = {}
    for gid in kv_chunks:
        if gid not in global_vdb_chunks:
            raise KeyError(f"Vektor chunk {gid} tidak ditemukan di global vdb_chunks.json!")
        vdb_chunks[gid] = global_vdb_chunks[gid]

    assert len(vdb_entities) == graph.number_of_nodes()
    assert len(vdb_chunks) == len(kv_chunks) == len(doc_chunks)

    # Tulis seluruh berkas hasil per dokumen
    nx.write_graphml(graph, out_dir / "graph_chunk_entity_relation.graphml")
    with open(out_dir / "kv_store_text_chunks.json", "w", encoding="utf-8") as f:
        json.dump(kv_chunks, f, ensure_ascii=False, indent=2)
    with open(out_dir / "vdb_entities.json", "w", encoding="utf-8") as f:
        json.dump(vdb_entities, f, ensure_ascii=False, indent=2)
    with open(out_dir / "vdb_chunks.json", "w", encoding="utf-8") as f:
        json.dump(vdb_chunks, f, ensure_ascii=False, indent=2)
    with open(out_dir / "extracted_chunks_checkpoint.jsonl", "w", encoding="utf-8") as f:
        for row in doc_ckpt_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    doc_duration = round(sum(float(r.get("duration", 0.0)) for r in doc_ckpt_rows), 2)
    summary = {
        "timestamp": datetime.now().isoformat(),
        "mode": "flat_1_layer_per_dokumen",
        "dokumen": doc_folder,
        "doc_title": meta["title"],
        "doc_canonical_id": doc_node_id,
        "llm_model": base_summary.get("llm_model", "gemma4:12b"),
        "embed_model": base_summary.get("embed_model", "bge-m3:latest"),
        "total_chunks": len(doc_chunks),
        "total_nodes": graph.number_of_nodes(),
        "total_edges": graph.number_of_edges(),
        "isolated_nodes": 0,
        "sum_chunk_llm_seconds": doc_duration,
    }
    with open(out_dir / "indexing_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(
        f"[OK] {doc_folder:<42} | Chunks: {len(doc_chunks):>3} | "
        f"Nodes: {graph.number_of_nodes():>4} | Edges: {graph.number_of_edges():>4} | Isolat: 0"
    )
    return summary


def main() -> None:
    proses_dir = Path(__file__).resolve().parent
    flat_root = proses_dir.parent
    repo_root = flat_root.parent

    chunking_dir = repo_root / "Chunking_universal" / "hasil"
    src_storage = flat_root / "hasil" / "storage_flat_gemma4"
    hasil_root = flat_root / "hasil"

    all_chunks = load_all_chunks(chunking_dir)
    cached = load_checkpoint(src_storage / "extracted_chunks_checkpoint.jsonl")

    with open(src_storage / "vdb_entities.json", "r", encoding="utf-8") as f:
        global_vdb_entities = json.load(f)
    with open(src_storage / "vdb_chunks.json", "r", encoding="utf-8") as f:
        global_vdb_chunks = json.load(f)
    with open(src_storage / "indexing_summary.json", "r", encoding="utf-8") as f:
        base_summary = json.load(f)

    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for c in all_chunks:
        grouped.setdefault(c["doc_folder"], []).append(c)

    print("=" * 86)
    print("SPLIT STORAGE FLAT GEMMA 4:12B -> 6 FOLDER PER DOKUMEN")
    print("=" * 86)

    ringkasan: List[Dict[str, Any]] = []
    for doc_folder in sorted(grouped.keys()):
        summary = build_doc_storage(
            doc_folder=doc_folder,
            doc_chunks=grouped[doc_folder],
            cached=cached,
            global_vdb_entities=global_vdb_entities,
            global_vdb_chunks=global_vdb_chunks,
            out_dir=hasil_root / doc_folder,
            base_summary=base_summary,
        )
        ringkasan.append(summary)

    with open(hasil_root / "ringkasan_indexing_flat.json", "w", encoding="utf-8") as f:
        json.dump(ringkasan, f, ensure_ascii=False, indent=2)

    print("=" * 86)
    print(f"SELESAI: {len(ringkasan)} folder dokumen terverifikasi 100%!")
    print("=" * 86)


if __name__ == "__main__":
    main()
