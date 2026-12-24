#!/usr/bin/env python3
# ==============================================================================
# Script Python: Tahap 5 - Penautan Graf 2-Lapis Gabungan & Embedding BGE-M3
# File         : merge_and_embed_2lapis.py
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Menautkan seluruh graf Lapisan 2 (Tahap 4) ke Graf Lapisan 1
#                (Tahap 2) mengikuti GraphHierarchyService.merge_and_link_graphs
#                v1.6.2 (chatbot-regulasi-id): remapping jangkar VersiPasal,
#                peleburan simpul nama identik, propagasi source_id induk/ayat,
#                ekspor gabungan.graphml & graf_terpadu.json, serta pembuatan
#                vektor BGE-M3 (vdb_entities.json & vdb_chunks.json) di hasil/.
# Changelog    :
#   - v0.1.0 (24-12-2026): Adaptasi standalone dari chatbot-regulasi-id v1.6.2.
# ==============================================================================

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import networkx as nx
import numpy as np

PROSES_ROOT = Path(__file__).resolve().parent.parent.parent
SHARED_DIR = PROSES_ROOT / "shared"
sys.path.insert(0, str(SHARED_DIR))

from schema_manager import normalize_text_spacing

SEP = "<SEP>"


def normalize_ollama_host(raw: str) -> str:
    host = raw.strip()
    if not host.startswith("http://") and not host.startswith("https://"):
        host = f"http://{host}"
    return host.replace("0.0.0.0", "127.0.0.1").rstrip("/")


def _join_sep(a: str, b: str) -> str:
    parts: List[str] = []
    for x in (a or "").split(SEP) + (b or "").split(SEP):
        x = x.strip()
        if x and x not in parts:
            parts.append(x)
    return SEP.join(parts)


def propagate_parent_source_ids(G: nx.Graph) -> int:
    """Propagasi source_id dua arah antara VersiPasal induk dan sub-ayat/angka (chatbot-regulasi-id v1.5.0)."""
    updated = 0
    vp_nodes = [n for n, d in G.nodes(data=True) if d.get("kelas") == "VersiPasal"]
    for n in vp_nodes:
        s_src = str(G.nodes[n].get("source_id") or "")
        if not s_src:
            continue
        base, sep_at, reg = str(n).partition("@")
        if not sep_at:
            continue
        m = re.match(r"^(.+/pasal/[^/@]+)/(?:ayat|angka)/.+", base)
        if m:
            parent_vp = f"{m.group(1)}@{reg}"
            if parent_vp in G:
                old_p = str(G.nodes[parent_vp].get("source_id") or "")
                merged = _join_sep(old_p, s_src)
                if merged != old_p:
                    G.nodes[parent_vp]["source_id"] = merged
                    updated += 1
    return updated


async def ollama_bge_m3_embed(
    texts: List[str], ollama_host: str, embed_model: str, batch_size: int = 16
) -> np.ndarray:
    url = f"{ollama_host}/api/embed"
    all_embeddings: List[List[float]] = []
    async with httpx.AsyncClient(timeout=180.0) as client:
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            res = await client.post(url, json={"model": embed_model, "input": batch})
            if res.status_code == 200:
                all_embeddings.extend(res.json()["embeddings"])
            else:
                for t in batch:
                    r2 = await client.post(
                        f"{ollama_host}/api/embeddings",
                        json={"model": embed_model, "prompt": t},
                    )
                    if r2.status_code == 200:
                        all_embeddings.append(r2.json()["embedding"])
                    else:
                        raise RuntimeError(f"Ollama Embed Error ({r2.status_code}): {r2.text}")
            if (i // batch_size) % 25 == 0 or i + batch_size >= len(texts):
                print(f"  [EMBED] {min(i + batch_size, len(texts))}/{len(texts)} vektor selesai...", flush=True)
    return np.array(all_embeddings, dtype=np.float32)


async def run_stage5(args: argparse.Namespace) -> None:
    stage5_dir = Path(__file__).resolve().parent.parent
    hierarki_root = PROSES_ROOT.parent
    final_hasil_dir = hierarki_root / "hasil"
    stage5_hasil_dir = stage5_dir / "hasil"
    final_hasil_dir.mkdir(parents=True, exist_ok=True)
    stage5_hasil_dir.mkdir(parents=True, exist_ok=True)

    meta_path = PROSES_ROOT / "1_metadata_regulasi" / "hasil" / "metadata_regulasi.json"
    l1_graphml_path = PROSES_ROOT / "2_graf_lapisan1_regulasi" / "hasil" / "lapisan1.graphml"
    jangkar_path = PROSES_ROOT / "2_graf_lapisan1_regulasi" / "hasil" / "jangkar.json"
    stage3_hasil = PROSES_ROOT / "3_persiapan_chunk_berjangkar" / "hasil"
    stage4_hasil = PROSES_ROOT / "4_indexing_lapisan2_minirag" / "hasil"

    ollama_host = normalize_ollama_host(args.ollama_host)
    t0 = time.time()

    print("=" * 78)
    print("TAHAP 5: PENAUTAN GRAF 2-LAPIS GABUNGAN & EMBEDDING BGE-M3")
    print("=" * 78, flush=True)

    G_merged = nx.read_graphml(str(l1_graphml_path))
    G_dir = nx.MultiDiGraph()
    for n_l1, d_l1 in G_merged.nodes(data=True):
        G_dir.add_node(n_l1, **dict(d_l1))
    for u_l1, v_l1, d_l1 in G_merged.edges(data=True):
        G_dir.add_edge(u_l1, v_l1, **dict(d_l1))

    l1_node_count = G_merged.number_of_nodes()
    l1_edge_count = G_merged.number_of_edges()

    jangkar_map = {
        normalize_text_spacing(k): v
        for k, v in json.loads(jangkar_path.read_text(encoding="utf-8")).items()
    }
    meta_data = json.loads(meta_path.read_text(encoding="utf-8"))

    # Indeks (sumber_eli, pasal_no, ayat, angka) -> VersiPasal ID
    versi_index: Dict[Tuple[str, str, Optional[str], Optional[str]], str] = {}
    for n_vp, d_vp in G_dir.nodes(data=True):
        if d_vp.get("kelas") != "VersiPasal":
            continue
        s_eli = str(d_vp.get("sumber") or "")
        base_vp = str(n_vp).partition("@")[0]
        m_p = re.search(r"/pasal/([^/@]+)", base_vp, re.I)
        if not s_eli or not m_p:
            continue
        p_no = m_p.group(1).upper()
        m_ay = re.search(r"/ayat/([^/@]+)", base_vp, re.I)
        m_ang = re.search(r"/angka/([^/@]+)", base_vp, re.I)
        versi_index.setdefault(
            (s_eli, p_no, m_ay.group(1).lower() if m_ay else None, m_ang.group(1) if m_ang else None),
            str(n_vp),
        )

    korpus_names: Dict[str, str] = {}
    for p in meta_data.get("peraturan", []):
        for alias in [p.get("label", ""), p.get("id", ""), p.get("induk_alias", "")] + list(p.get("alias") or []):
            if alias:
                korpus_names[normalize_text_spacing(alias)] = p["id"]

    # Muat seluruh 645 chunks berjangkar ke kv_store_text_chunks.json
    kv_chunks: Dict[str, Dict[str, Any]] = {}
    for p in meta_data.get("peraturan", []):
        doc_folder = p["doc_folder"]
        cpath = stage3_hasil / doc_folder / "chunks_berjangkar.json"
        if cpath.exists():
            for c in json.loads(cpath.read_text(encoding="utf-8")):
                kv_chunks[c["chunk_id"]] = c

    # Penautan seluruh graf L2 dari Tahap 4
    l2_dirs = sorted(
        d for d in stage4_hasil.iterdir()
        if d.is_dir() and (d / "graph_chunk_entity_relation.graphml").exists()
    )
    if not l2_dirs:
        raise FileNotFoundError(f"Tidak ada graf L2 di {stage4_hasil}. Jalankan Tahap 4 dulu.")

    anchored_links = 0
    fallback_links = 0
    l2_norm_nodes = 0
    l2_edges_added = 0

    for l2_doc_dir in l2_dirs:
        doc_folder = l2_doc_dir.name
        cpath = stage3_hasil / doc_folder / "chunks_berjangkar.json"
        chunks_dict = {c["chunk_id"]: c for c in json.loads(cpath.read_text(encoding="utf-8"))} if cpath.exists() else {}
        doc_sumber_eli = next((str(c.get("peraturan_id")) for c in chunks_dict.values() if c.get("peraturan_id")), "")

        G_l2 = nx.read_graphml(str(l2_doc_dir / "graph_chunk_entity_relation.graphml"))
        g_dir_path = l2_doc_dir / "graph_l2_directed.json"
        G_l2_dir = G_l2
        if g_dir_path.exists():
            raw_d = json.loads(g_dir_path.read_text(encoding="utf-8"))
            G_l2_dir = nx.node_link_graph(
                raw_d,
                edges="edges" if "edges" in raw_d else "links",
                multigraph=bool(raw_d.get("multigraph", True)),
                directed=bool(raw_d.get("directed", True)),
            )

        node_mapping: Dict[str, str] = {}
        for n, d in G_l2.nodes(data=True):
            n_clean = normalize_text_spacing(n)
            etype = str(d.get("entity_type") or "konsep").lower()
            target_id = n_clean

            if etype == "struktur":
                if n_clean in jangkar_map:
                    target_id = jangkar_map[n_clean]
                    anchored_links += 1
                else:
                    matched_vp = None
                    if doc_sumber_eli:
                        m_str = re.search(
                            r"\bPasal\s+(\d+[A-Z]?)(?:\s+ayat\s+\((\d+[a-z]?)\))?(?:\s+angka\s+(\d+))?",
                            n_clean,
                            re.I,
                        )
                        if m_str:
                            p_no = m_str.group(1).upper()
                            ay = m_str.group(2).lower() if m_str.group(2) else None
                            ang = m_str.group(3) if m_str.group(3) else None
                            matched_vp = (
                                versi_index.get((doc_sumber_eli, p_no, ay, ang))
                                or versi_index.get((doc_sumber_eli, p_no, ay, None))
                                or versi_index.get((doc_sumber_eli, p_no, None, None))
                            )
                    if matched_vp:
                        target_id = matched_vp
                        fallback_links += 1
                    else:
                        for c_id in str(d.get("source_id", "")).split(SEP):
                            v_ids = chunks_dict.get(c_id, {}).get("versi_id", [])
                            if v_ids:
                                target_id = v_ids[0]
                                fallback_links += 1
                                break
            elif etype == "dasar_hukum" and n_clean in korpus_names:
                target_id = korpus_names[n_clean]

            node_mapping[n] = target_id

            for G_target in (G_merged, G_dir):
                if target_id in G_target:
                    old_desc = str(G_target.nodes[target_id].get("description") or "")
                    new_desc = str(d.get("description") or "")
                    if new_desc:
                        G_target.nodes[target_id]["description"] = _join_sep(old_desc, new_desc)
                    old_src = str(G_target.nodes[target_id].get("source_id") or "")
                    new_src = str(d.get("source_id") or "")
                    if new_src:
                        G_target.nodes[target_id]["source_id"] = _join_sep(old_src, new_src)
                else:
                    G_target.add_node(
                        target_id,
                        kelas="NormaL2",
                        entity_name=str(d.get("entity_name") or n),
                        entity_type=etype,
                        description=str(d.get("description") or ""),
                        source_id=str(d.get("source_id") or ""),
                        lapisan="2",
                    )
                    if G_target is G_merged:
                        l2_norm_nodes += 1

        for u, v, edata in G_l2_dir.edges(data=True):
            mu, mv = node_mapping.get(u, u), node_mapping.get(v, v)
            if mu == mv or mu not in G_merged or mv not in G_merged:
                continue
            kw = str(edata.get("keywords") or "relasi_norma")
            desc = str(edata.get("description") or "")
            src_id = str(edata.get("source_id") or "")
            weight = float(edata.get("weight", 8.0))

            G_merged.add_edge(mu, mv, relasi=kw, keywords=kw, description=desc, source_id=src_id, weight=weight, lapisan="2")
            G_dir.add_edge(mu, mv, relasi=kw, keywords=kw, description=desc, source_id=src_id, weight=weight, lapisan="2")
            l2_edges_added += 1

        print(f"  [MERGE] {doc_folder:<42} | L2 nodes: {G_l2.number_of_nodes():>4} | L2 edges: {G_l2.number_of_edges():>4}")

    prop_count = propagate_parent_source_ids(G_merged)
    propagate_parent_source_ids(G_dir)
    print(f"  [PROPAGATE] source_id dipropagasikan ke {prop_count} VersiPasal induk.")

    # Ekspor Graf Gabungan (GraphML + Directed JSON) & KV Chunks
    nx.write_graphml(G_merged, final_hasil_dir / "gabungan.graphml")
    (final_hasil_dir / "graf_terpadu.json").write_text(
        json.dumps(nx.node_link_data(G_dir, edges="edges"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (final_hasil_dir / "kv_store_text_chunks.json").write_text(
        json.dumps(kv_chunks, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Buat vektor embedding BGE-M3 untuk seluruh node (L1 + L2) dan seluruh 645 chunks
    if not args.skip_embed:
        print("\nMembuat Vektor Embedding BGE-M3 (1024-dim) untuk seluruh node (L1 + L2)...", flush=True)
        node_keys = list(G_merged.nodes.keys())
        node_texts = [
            f"{G_merged.nodes[k].get('label') or G_merged.nodes[k].get('entity_name') or k}: "
            f"{G_merged.nodes[k].get('description') or G_merged.nodes[k].get('teks') or ''}"[:1500]
            for k in node_keys
        ]
        node_vecs = await ollama_bge_m3_embed(node_texts, ollama_host, args.embed_model)
        vdb_entities = {
            k: {
                "entity_name": str(G_merged.nodes[k].get("label") or G_merged.nodes[k].get("entity_name") or k),
                "entity_type": str(G_merged.nodes[k].get("entity_type") or G_merged.nodes[k].get("kelas") or "konsep"),
                "kelas": str(G_merged.nodes[k].get("kelas") or "NormaL2"),
                "description": str(G_merged.nodes[k].get("description") or G_merged.nodes[k].get("teks") or "")[:1000],
                "source_id": str(G_merged.nodes[k].get("source_id") or ""),
                "__vector__": node_vecs[i].tolist(),
            }
            for i, k in enumerate(node_keys)
        }
        (final_hasil_dir / "vdb_entities.json").write_text(
            json.dumps(vdb_entities, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        print("\nMembuat Vektor Embedding BGE-M3 (1024-dim) untuk seluruh chunks...", flush=True)
        chunk_keys = list(kv_chunks.keys())
        chunk_vecs = await ollama_bge_m3_embed(
            [kv_chunks[k]["content"] for k in chunk_keys], ollama_host, args.embed_model
        )
        vdb_chunks = {
            k: {
                "chunk_id": k,
                "doc_folder": kv_chunks[k].get("doc_folder", ""),
                "peraturan_id": kv_chunks[k].get("peraturan_id", ""),
                "versi_id": kv_chunks[k].get("versi_id", []),
                "__vector__": chunk_vecs[i].tolist(),
            }
            for i, k in enumerate(chunk_keys)
        }
        (final_hasil_dir / "vdb_chunks.json").write_text(
            json.dumps(vdb_chunks, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    durasi = round(time.time() - t0, 2)
    laporan = {
        "timestamp": datetime.now().isoformat(),
        "mode": "hierarki_2_lapis",
        "llm_model": args.llm_model,
        "embed_model": args.embed_model,
        "l1_nodes": l1_node_count,
        "l1_edges": l1_edge_count,
        "l2_norm_nodes_added": l2_norm_nodes,
        "l2_edges_added": l2_edges_added,
        "anchored_exact_links": anchored_links,
        "anchored_fallback_links": fallback_links,
        "propagated_parent_sources": prop_count,
        "total_merged_nodes": G_merged.number_of_nodes(),
        "total_merged_edges": G_merged.number_of_edges(),
        "total_chunks": len(kv_chunks),
        "duration_seconds": durasi,
    }
    (stage5_hasil_dir / "laporan_gabungan.json").write_text(json.dumps(laporan, ensure_ascii=False, indent=2), encoding="utf-8")
    (final_hasil_dir / "indexing_summary.json").write_text(json.dumps(laporan, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 78)
    print(f"TAHAP 5 SELESAI ({durasi}s): {G_merged.number_of_nodes()} Nodes | {G_merged.number_of_edges()} Edges")
    print(f"Output Final: {final_hasil_dir}")
    print("=" * 78, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tahap 5: Penautan Graf 2-Lapis Gabungan & Embedding BGE-M3")
    parser.add_argument("--ollama-host", type=str, default=os.getenv("OLLAMA_HOST", "http://127.0.0.1:11437"))
    parser.add_argument("--llm-model", type=str, default=os.getenv("OLLAMA_MODEL", "gemma3:12b"))
    parser.add_argument("--embed-model", type=str, default=os.getenv("OLLAMA_EMBED_MODEL", "bge-m3:latest"))
    parser.add_argument("--skip-embed", action="store_true")
    args = parser.parse_args()
    asyncio.run(run_stage5(args))


if __name__ == "__main__":
    main()
