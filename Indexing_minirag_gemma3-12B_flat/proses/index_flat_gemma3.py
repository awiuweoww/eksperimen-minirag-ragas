#!/usr/bin/env python3
# ==============================================================================
# Script Python: Indexing MiniRAG Flat (Gemma 3:12B + BGE-M3) - Per Dokumen
# File         : index_flat_gemma3.py
# Version      : 0.2.0
# Author       : Chandra Supriatna
# Description  : Membangun Knowledge Graph MiniRAG Flat (1 lapis) secara terpisah
#                per dokumen regulasi dari Chunking_universal/hasil/*/chunks.json
#                menggunakan Ollama Gemma 3:12B dan BGE-M3 (1024-dim).
#                Setiap dokumen disimpan ke Indexing_minirag_gemma3-12B_flat/hasil/<Nama_Dokumen>/.
# Changelog    :
#   - v0.1.0 (22-12-2026): Varian Gemma 3:12B apple-to-apple dengan index_flat_gemma4.py.
#   - v0.2.0 (22-12-2026): Simpan hasil terpisah per folder dokumen (sesuai baseline
#                          scenario-legal-graph-rag/KnowledgeBase/indexingPerikanan).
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from normalisasi_entitas import (
    canonical_name,
    canonical_type,
    dedup_graph,
    is_junk,
    report,
)
from prompt_id_revisi import (
    DEFAULT_COMPLETION_DELIMITER,
    DEFAULT_ENTITY_TYPES,
    DEFAULT_RECORD_DELIMITER,
    DEFAULT_TUPLE_DELIMITER,
    PROMPTS,
)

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

ALLOWED_ENTITY_TYPES = set(t.lower() for t in DEFAULT_ENTITY_TYPES)


def normalize_ollama_host(raw: str) -> str:
    host = raw.strip()
    if not host.startswith("http://") and not host.startswith("https://"):
        host = f"http://{host}"
    return host.replace("0.0.0.0", "127.0.0.1").rstrip("/")


def extract_balanced_tuples(text: str) -> List[str]:
    records: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "(":
            start = i
            depth = 1
            i += 1
            in_quote = False
            quote_char = None
            while i < n and depth > 0:
                char = text[i]
                if char in ('"', "'") and (i == 0 or text[i - 1] != "\\"):
                    if not in_quote:
                        in_quote = True
                        quote_char = char
                    elif quote_char == char:
                        in_quote = False
                        quote_char = None
                elif not in_quote:
                    if char == "(":
                        depth += 1
                    elif char == ")":
                        depth -= 1
                i += 1
            if depth == 0:
                records.append(text[start + 1 : i - 1].strip())
        else:
            i += 1
    return records


def parse_extracted_records(
    raw_text: str, default_reg: Optional[str] = None
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    entities: List[Dict[str, Any]] = []
    relationships: List[Dict[str, Any]] = []

    text = re.sub(r"```[a-zA-Z]*", "", raw_text)
    text = text.replace("<|SELESAI|>", "").replace("<|COMPLETE|>", "").replace("```", "")

    cleaned_lower = text.strip().lower()
    if not cleaned_lower or cleaned_lower in ("cukup jelas", "cukup jelas.", "<|selesai|>"):
        return entities, relationships

    for rec in extract_balanced_tuples(text):
        rec = rec.strip()
        sep = "<|>" if "<|>" in rec else "|"
        parts = [p.strip().strip("\"'`") for p in rec.split(sep)]
        if not parts:
            continue

        lead = parts[0].strip().lower()

        if lead in ("entity", "entitas") and len(parts) >= 2:
            raw_name = parts[1].strip()
            if is_junk(raw_name):
                continue
            c_name = canonical_name(raw_name, default_reg=default_reg)
            if is_junk(c_name):
                continue

            raw_type = parts[2].strip() if len(parts) > 2 else "konsep"
            c_type = canonical_type(raw_type)
            if c_type not in ALLOWED_ENTITY_TYPES:
                c_type = "konsep"

            desc = parts[3].strip() if len(parts) > 3 else ""
            entities.append({"name": c_name, "type": c_type, "description": desc})

        elif lead in ("relationship", "hubungan", "relasi") and len(parts) >= 3:
            raw_src = parts[1].strip()
            raw_tgt = parts[2].strip()
            if is_junk(raw_src) or is_junk(raw_tgt):
                continue

            c_src = canonical_name(raw_src, default_reg=default_reg)
            c_tgt = canonical_name(raw_tgt, default_reg=default_reg)
            if is_junk(c_src) or is_junk(c_tgt) or c_src == c_tgt:
                continue

            desc = parts[3].strip() if len(parts) > 3 else ""
            keywords = parts[4].strip() if len(parts) > 4 else "hubungan hukum"
            weight = 8.0
            if len(parts) > 5:
                try:
                    weight = float(re.sub(r"[^0-9.]", "", parts[5]))
                except ValueError:
                    weight = 8.0
            relationships.append(
                {
                    "src": c_src,
                    "tgt": c_tgt,
                    "description": desc,
                    "keywords": keywords,
                    "weight": weight,
                }
            )

        elif lead not in ("content_keywords", "keywords"):
            if len(parts) >= 3 and parts[1].strip().lower() in ALLOWED_ENTITY_TYPES:
                raw_name = parts[0].strip()
                if not is_junk(raw_name):
                    c_name = canonical_name(raw_name, default_reg=default_reg)
                    if not is_junk(c_name):
                        entities.append(
                            {
                                "name": c_name,
                                "type": parts[1].strip().lower(),
                                "description": parts[2].strip(),
                            }
                        )
            elif len(parts) >= 3 and not is_junk(parts[0]) and not is_junk(parts[1]):
                c_src = canonical_name(parts[0].strip(), default_reg=default_reg)
                c_tgt = canonical_name(parts[1].strip(), default_reg=default_reg)
                if not is_junk(c_src) and not is_junk(c_tgt) and c_src != c_tgt:
                    desc = parts[2].strip() if len(parts) > 2 else ""
                    kw = parts[3].strip() if len(parts) > 3 else "hubungan hukum"
                    relationships.append(
                        {
                            "src": c_src,
                            "tgt": c_tgt,
                            "description": desc,
                            "keywords": kw,
                            "weight": 8.0,
                        }
                    )

    return entities, relationships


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
    return np.array(all_embeddings, dtype=np.float32)


def load_doc_chunks(doc_dir: Path) -> Tuple[Dict[str, str], List[Dict[str, Any]]]:
    doc_folder = doc_dir.name
    meta = DOC_METADATA.get(
        doc_folder,
        {
            "canonical_id": canonical_name(doc_folder.replace("_", " ")),
            "title": doc_folder.replace("_", " "),
            "description": f"Peraturan perundang-undangan {doc_folder.replace('_', ' ')}",
        },
    )
    with open(doc_dir / "chunks.json", "r", encoding="utf-8") as f:
        chunks = json.load(f)

    items: List[Dict[str, Any]] = []
    for idx, c in enumerate(chunks):
        raw_cid = c.get("chunk_id") or f"c_{idx+1:04d}"
        items.append(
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
    return meta, items


def load_checkpoint(ckpt_path: Path) -> Dict[str, Dict[str, Any]]:
    cache: Dict[str, Dict[str, Any]] = {}
    if not ckpt_path.exists():
        return cache
    with open(ckpt_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                cid = row.get("global_chunk_id")
                if cid:
                    cache[cid] = row
            except json.JSONDecodeError:
                continue
    return cache


async def extract_chunk(
    idx: int,
    total: int,
    item: Dict[str, Any],
    sem: asyncio.Semaphore,
    client: httpx.AsyncClient,
    ollama_host: str,
    llm_model: str,
    num_predict: int,
    ckpt_path: Path,
    ckpt_lock: asyncio.Lock,
) -> Dict[str, Any]:
    chunk_text = item["content"]
    pasal_ref = item["pasal_ref"]
    doc_canonical_id = item["doc_canonical_id"]
    gid = item["global_chunk_id"]

    prompt_extract = PROMPTS["entity_extraction"].format(
        tuple_delimiter=DEFAULT_TUPLE_DELIMITER,
        record_delimiter=DEFAULT_RECORD_DELIMITER,
        completion_delimiter=DEFAULT_COMPLETION_DELIMITER,
        entity_types=",".join(DEFAULT_ENTITY_TYPES),
        input_text=chunk_text,
    )

    payload = {
        "model": llm_model,
        "messages": [{"role": "user", "content": prompt_extract}],
        "stream": False,
        "options": {"num_predict": num_predict, "temperature": 0.0},
    }

    async with sem:
        t0 = time.time()
        last_err: Optional[Exception] = None
        full_text = ""
        for attempt in range(1, 4):
            try:
                res = await client.post(
                    f"{ollama_host}/api/chat", json=payload, timeout=240.0
                )
                res.raise_for_status()
                msg_obj = res.json().get("message", {})
                content = msg_obj.get("content", "")
                thinking = msg_obj.get("thinking", "")
                full_text = content if content.strip() else thinking
                last_err = None
                break
            except Exception as e:
                last_err = e
                wait_s = attempt * 3
                print(f"  [RETRY {attempt}/3] {gid} error: {e} -> tunggu {wait_s}s", flush=True)
                await asyncio.sleep(wait_s)

        if last_err is not None:
            raise RuntimeError(f"Gagal mengekstrak {gid} setelah 3 percobaan: {last_err}")

        entities, relationships = parse_extracted_records(
            full_text, default_reg=doc_canonical_id
        )

        unique_entities: Dict[str, Dict[str, Any]] = {}
        for e in entities:
            if e["name"] not in unique_entities:
                unique_entities[e["name"]] = e
        entities = list(unique_entities.values())

        duration = round(time.time() - t0, 2)
        record = {
            "global_chunk_id": gid,
            "doc_folder": item["doc_folder"],
            "doc_canonical_id": doc_canonical_id,
            "doc_title": item["doc_title"],
            "pasal_ref": pasal_ref,
            "entities": entities,
            "relationships": relationships,
            "duration": duration,
        }

        async with ckpt_lock:
            with open(ckpt_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

        print(
            f"  [{idx+1:03d}/{total:03d}] {pasal_ref[:26]:<26} | Ent: {len(entities):<2} | Rel: {len(relationships):<2} | {duration:5.2f}s",
            flush=True,
        )
        return record


async def index_single_document(
    doc_dir: Path,
    hasil_root: Path,
    args: argparse.Namespace,
    ollama_host: str,
) -> Dict[str, Any]:
    doc_folder = doc_dir.name
    meta, doc_chunks = load_doc_chunks(doc_dir)
    if args.limit and args.limit > 0:
        doc_chunks = doc_chunks[: args.limit]
    total_chunks = len(doc_chunks)

    out_dir = hasil_root / doc_folder
    out_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = out_dir / "extracted_chunks_checkpoint.jsonl"

    if args.reset_checkpoint and ckpt_path.exists():
        ckpt_path.unlink()

    cached = load_checkpoint(ckpt_path)

    print("\n" + "=" * 78)
    print(f"[DOKUMEN] {doc_folder} ({total_chunks} chunks) | Checkpoint: {len(cached)}/{total_chunks}")
    print("=" * 78, flush=True)

    t_doc = time.time()
    sem = asyncio.Semaphore(args.concurrency)
    ckpt_lock = asyncio.Lock()

    pending_tasks = []
    async with httpx.AsyncClient(timeout=240.0) as client:
        for i, item in enumerate(doc_chunks):
            if item["global_chunk_id"] in cached:
                continue
            pending_tasks.append(
                extract_chunk(
                    idx=i,
                    total=total_chunks,
                    item=item,
                    sem=sem,
                    client=client,
                    ollama_host=ollama_host,
                    llm_model=args.llm_model,
                    num_predict=args.num_predict,
                    ckpt_path=ckpt_path,
                    ckpt_lock=ckpt_lock,
                )
            )
        if pending_tasks:
            new_records = await asyncio.gather(*pending_tasks)
            for rec in new_records:
                cached[rec["global_chunk_id"]] = rec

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

    for item in doc_chunks:
        gid = item["global_chunk_id"]
        rec = cached[gid]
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
    report(graph, f"Final {doc_folder}")

    nx.write_graphml(graph, out_dir / "graph_chunk_entity_relation.graphml")
    with open(out_dir / "kv_store_text_chunks.json", "w", encoding="utf-8") as f:
        json.dump(kv_chunks, f, ensure_ascii=False, indent=2)

    all_node_keys = list(graph.nodes.keys())
    node_texts = [
        f"{graph.nodes[k].get('entity_name', k)}: {graph.nodes[k].get('description', '')}"
        for k in all_node_keys
    ]
    node_vecs = await ollama_bge_m3_embed(node_texts, ollama_host, args.embed_model)
    vdb_entities = {
        k: {
            "entity_name": graph.nodes[k].get("entity_name", k),
            "entity_type": graph.nodes[k].get("entity_type", "konsep"),
            "description": graph.nodes[k].get("description", ""),
            "source_id": graph.nodes[k].get("source_id", ""),
            "__vector__": node_vecs[i].tolist(),
        }
        for i, k in enumerate(all_node_keys)
    }
    with open(out_dir / "vdb_entities.json", "w", encoding="utf-8") as f:
        json.dump(vdb_entities, f, ensure_ascii=False, indent=2)

    chunk_keys = list(kv_chunks.keys())
    chunk_vecs = await ollama_bge_m3_embed(
        [kv_chunks[k]["content"] for k in chunk_keys], ollama_host, args.embed_model
    )
    vdb_chunks = {
        k: {
            "chunk_id": k,
            "doc_folder": kv_chunks[k]["doc_folder"],
            "doc_title": kv_chunks[k]["doc_title"],
            "pasal": kv_chunks[k]["pasal"],
            "__vector__": chunk_vecs[i].tolist(),
        }
        for i, k in enumerate(chunk_keys)
    }
    with open(out_dir / "vdb_chunks.json", "w", encoding="utf-8") as f:
        json.dump(vdb_chunks, f, ensure_ascii=False, indent=2)

    durasi = round(time.time() - t_doc, 2)
    summary = {
        "timestamp": datetime.now().isoformat(),
        "mode": "flat_1_layer_per_dokumen",
        "dokumen": doc_folder,
        "doc_title": meta["title"],
        "doc_canonical_id": doc_node_id,
        "llm_model": args.llm_model,
        "embed_model": args.embed_model,
        "total_chunks": total_chunks,
        "total_nodes": graph.number_of_nodes(),
        "total_edges": graph.number_of_edges(),
        "isolated_nodes": 0,
        "duration_seconds": durasi,
        "duration_minutes": round(durasi / 60, 2),
    }
    with open(out_dir / "indexing_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(
        f"[SELESAI] {doc_folder}: {graph.number_of_nodes()} Nodes | {graph.number_of_edges()} Edges ({durasi/60:.2f} menit)",
        flush=True,
    )
    return summary


async def run_all(args: argparse.Namespace) -> None:
    proses_dir = Path(__file__).resolve().parent
    flat_root = proses_dir.parent
    repo_root = flat_root.parent

    chunking_dir = Path(args.chunking_dir).resolve() if args.chunking_dir else (repo_root / "Chunking_universal" / "hasil")
    hasil_root = Path(args.working_dir).resolve() if args.working_dir else (flat_root / "hasil")
    hasil_root.mkdir(parents=True, exist_ok=True)
    ollama_host = normalize_ollama_host(args.ollama_host)

    if args.doc:
        doc_dirs = [chunking_dir / args.doc]
    else:
        doc_dirs = sorted(
            p for p in chunking_dir.iterdir() if p.is_dir() and (p / "chunks.json").exists()
        )
    if not doc_dirs:
        raise FileNotFoundError(f"Tidak ditemukan chunks.json di: {chunking_dir}")

    print("=" * 78)
    print("INDEXING MINIRAG FLAT (1 LAPIS PER DOKUMEN) — GEMMA 3:12B + BGE-M3")
    print(f"Ollama Host  : {ollama_host}")
    print(f"LLM Model    : {args.llm_model}")
    print(f"Embed Model  : {args.embed_model}")
    print(f"Concurrency  : {args.concurrency} parallel slots")
    print(f"Jumlah Dok   : {len(doc_dirs)}")
    print(f"Target Hasil : {hasil_root}/<Nama_Dokumen>/")
    print("=" * 78, flush=True)

    async with httpx.AsyncClient(timeout=15.0) as ping_client:
        r = await ping_client.get(f"{ollama_host}/api/version")
        r.raise_for_status()
        print(f"[OK] Terhubung ke Ollama ({r.json().get('version', 'unknown')}) di {ollama_host}", flush=True)

    t0 = time.time()
    ringkasan: List[Dict[str, Any]] = []
    for doc_dir in doc_dirs:
        ringkasan.append(await index_single_document(doc_dir, hasil_root, args, ollama_host))

    with open(hasil_root / "ringkasan_indexing_flat.json", "w", encoding="utf-8") as f:
        json.dump(ringkasan, f, ensure_ascii=False, indent=2)

    print("\n" + "=" * 78)
    print(f"SEMUA {len(ringkasan)} DOKUMEN SELESAI DALAM {(time.time() - t0)/60:.2f} MENIT!")
    print("=" * 78, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Indexing MiniRAG Flat Per Dokumen (Gemma 3:12B + BGE-M3)"
    )
    parser.add_argument("--ollama-host", type=str, default=os.getenv("OLLAMA_HOST", "http://a100:11437"))
    parser.add_argument("--llm-model", type=str, default=os.getenv("OLLAMA_MODEL", "gemma3:12b"))
    parser.add_argument("--embed-model", type=str, default=os.getenv("OLLAMA_EMBED_MODEL", "bge-m3:latest"))
    parser.add_argument("--concurrency", type=int, default=int(os.getenv("CONCURRENCY", "8")))
    parser.add_argument("--num-predict", type=int, default=int(os.getenv("NUM_PREDICT", "3072")))
    parser.add_argument("--doc", type=str, default=None, help="Proses 1 folder dokumen spesifik (opsional)")
    parser.add_argument("--chunking-dir", type=str, default=None)
    parser.add_argument("--working-dir", type=str, default=None)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--reset-checkpoint", action="store_true")
    args = parser.parse_args()

    asyncio.run(run_all(args))


if __name__ == "__main__":
    main()
