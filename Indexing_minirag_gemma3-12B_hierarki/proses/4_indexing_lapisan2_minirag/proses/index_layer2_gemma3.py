#!/usr/bin/env python3
# ==============================================================================
# Script Python: Tahap 4 - Ekstraksi Norma Lapisan 2 (Gemma 3:12B, Berjangkar)
# File         : index_layer2_gemma3.py
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Menjalankan ekstraksi LLM Lapisan 2 (kewajiban, hak, tindak_pidana,
#                sanksi, pihak, konsep, struktur jangkar) menggunakan prompt
#                v5.1.0-skema dari chatbot-regulasi-id pada seluruh chunk
#                berjangkar (594 chunks) dengan Ollama Gemma 3:12B (tanpa think),
#                checkpoint JSONL per dokumen, dan pelestarian arah edge
#                (graph_l2_directed.json + graph_chunk_entity_relation.graphml).
# Changelog    :
#   - v0.1.0 (24-12-2026): Varian Gemma 3:12B apple-to-apple dengan index_layer2_gemma4.py.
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

PROSES_ROOT = Path(__file__).resolve().parent.parent.parent
SHARED_DIR = PROSES_ROOT / "shared"
sys.path.insert(0, str(SHARED_DIR))

from prompts_layer2 import (
    DEFAULT_COMPLETION_DELIMITER,
    DEFAULT_ENTITY_TYPES,
    DEFAULT_RECORD_DELIMITER,
    DEFAULT_TUPLE_DELIMITER,
    PROMPTS,
)

SEP = "<SEP>"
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


def parse_extracted_records(raw_text: str) -> Tuple[List[Dict[str, str]], List[Dict[str, Any]]]:
    entities: List[Dict[str, str]] = []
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
            raw_type = parts[2].strip().lower() if len(parts) > 2 else "konsep"
            if raw_type not in ALLOWED_ENTITY_TYPES:
                raw_type = "konsep"
            desc = parts[3].strip() if len(parts) > 3 else ""
            if raw_name and raw_name.lower() not in ("<entity_name>", "entity_name", "name"):
                entities.append({"name": raw_name, "type": raw_type, "description": desc})

        elif lead in ("relationship", "hubungan", "relasi") and len(parts) >= 3:
            src = parts[1].strip()
            tgt = parts[2].strip()
            if not src or not tgt or src == tgt:
                continue
            if src.lower() in ("<source_entity>", "source_entity") or tgt.lower() in ("<target_entity>", "target_entity"):
                continue
            desc = parts[3].strip() if len(parts) > 3 else ""
            kw = parts[4].strip() if len(parts) > 4 else "hubungan hukum"
            weight = 8.0
            if len(parts) > 5:
                try:
                    weight = float(re.sub(r"[^0-9.]", "", parts[5]))
                except ValueError:
                    weight = 8.0
            relationships.append(
                {
                    "src": src,
                    "tgt": tgt,
                    "description": desc,
                    "keywords": kw,
                    "weight": weight,
                }
            )

    return entities, relationships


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
                cid = row.get("chunk_id")
                if cid:
                    cache[cid] = row
            except json.JSONDecodeError:
                continue
    return cache


async def extract_single_chunk(
    idx: int,
    total: int,
    chunk: Dict[str, Any],
    sem: asyncio.Semaphore,
    client: httpx.AsyncClient,
    ollama_host: str,
    llm_model: str,
    num_predict: int,
    use_think_false: bool,
    ckpt_path: Path,
    ckpt_lock: asyncio.Lock,
) -> Dict[str, Any]:
    cid = chunk["chunk_id"]
    pasal_ref = chunk.get("pasal_ref") or "Umum"
    chunk_text = chunk["content"]

    prompt_extract = PROMPTS["entity_extraction"].format(
        tuple_delimiter=DEFAULT_TUPLE_DELIMITER,
        record_delimiter=DEFAULT_RECORD_DELIMITER,
        completion_delimiter=DEFAULT_COMPLETION_DELIMITER,
        entity_types=",".join(DEFAULT_ENTITY_TYPES),
        input_text=chunk_text,
    )

    payload: Dict[str, Any] = {
        "model": llm_model,
        "messages": [{"role": "user", "content": prompt_extract}],
        "stream": False,
        "options": {"num_predict": num_predict, "temperature": 0.0, "num_ctx": 16384},
    }
    if use_think_false:
        payload["think"] = False

    async with sem:
        t0 = time.time()
        last_err: Optional[Exception] = None
        full_text = ""
        for attempt in range(1, 4):
            try:
                res = await client.post(f"{ollama_host}/api/chat", json=payload, timeout=240.0)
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
                print(f"  [RETRY {attempt}/3] {cid} error: {e} -> tunggu {wait_s}s", flush=True)
                await asyncio.sleep(wait_s)

        if last_err is not None:
            raise RuntimeError(f"Gagal ekstrak L2 untuk {cid} setelah 3 percobaan: {last_err}")

        entities, relationships = parse_extracted_records(full_text)
        uniq_ent: Dict[str, Dict[str, str]] = {}
        for e in entities:
            if e["name"] not in uniq_ent:
                uniq_ent[e["name"]] = e
        entities = list(uniq_ent.values())

        durasi = round(time.time() - t0, 2)
        record = {
            "chunk_id": cid,
            "pasal_ref": pasal_ref,
            "versi_id": chunk.get("versi_id", []),
            "entities": entities,
            "relationships": relationships,
            "duration": durasi,
        }

        async with ckpt_lock:
            with open(ckpt_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

        print(
            f"  [{idx+1:03d}/{total:03d}] {pasal_ref[:26]:<26} | Ent: {len(entities):<2} | Rel: {len(relationships):<2} | {durasi:5.2f}s",
            flush=True,
        )
        return record


def build_l2_graphs(
    sub_chunks: List[Dict[str, Any]],
    cached: Dict[str, Dict[str, Any]],
    out_dir: Path,
) -> Tuple[int, int]:
    G_undir = nx.Graph()
    G_dir = nx.MultiDiGraph()

    for chunk in sub_chunks:
        cid = chunk["chunk_id"]
        rec = cached[cid]
        for ent in rec["entities"]:
            name = ent["name"]
            etype = ent["type"]
            desc = ent["description"]
            for G in (G_undir, G_dir):
                if name not in G:
                    G.add_node(name, entity_name=name, entity_type=etype, description=desc, source_id=cid)
                else:
                    old_desc = G.nodes[name].get("description", "")
                    if desc and desc not in old_desc:
                        G.nodes[name]["description"] = f"{old_desc} {SEP} {desc}".strip() if old_desc else desc
                    old_src = G.nodes[name].get("source_id", "")
                    if cid not in old_src.split(SEP):
                        G.nodes[name]["source_id"] = f"{old_src}{SEP}{cid}" if old_src else cid

        for rel in rec["relationships"]:
            s, t = rel["src"], rel["tgt"]
            for G in (G_undir, G_dir):
                if s not in G:
                    G.add_node(s, entity_name=s, entity_type="konsep", description="", source_id=cid)
                if t not in G:
                    G.add_node(t, entity_name=t, entity_type="konsep", description="", source_id=cid)
            if G_undir.has_edge(s, t):
                G_undir.edges[s, t]["weight"] = float(G_undir.edges[s, t].get("weight", 8.0)) + 1.0
            else:
                G_undir.add_edge(
                    s,
                    t,
                    weight=rel["weight"],
                    description=rel["description"],
                    keywords=rel["keywords"],
                    source_id=cid,
                )
            G_dir.add_edge(
                s,
                t,
                weight=rel["weight"],
                description=rel["description"],
                keywords=rel["keywords"],
                source_id=cid,
            )

    nx.write_graphml(G_undir, out_dir / "graph_chunk_entity_relation.graphml")
    dir_data = nx.node_link_data(G_dir, edges="edges")
    (out_dir / "graph_l2_directed.json").write_text(
        json.dumps(dir_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return G_undir.number_of_nodes(), G_undir.number_of_edges()


async def run_stage4(args: argparse.Namespace) -> None:
    stage4_dir = Path(__file__).resolve().parent.parent
    stage3_hasil = PROSES_ROOT / "3_persiapan_chunk_berjangkar" / "hasil"
    hasil_root = stage4_dir / "hasil"
    hasil_root.mkdir(parents=True, exist_ok=True)

    ollama_host = normalize_ollama_host(args.ollama_host)
    use_think_false = "gemma4" in args.llm_model.lower()

    if args.doc:
        doc_dirs = [stage3_hasil / args.doc]
    else:
        doc_dirs = sorted(
            p for p in stage3_hasil.iterdir() if p.is_dir() and (p / "chunks_berjangkar.json").exists()
        )
    if not doc_dirs:
        raise FileNotFoundError(f"Tidak ada chunks_berjangkar.json di {stage3_hasil}. Jalankan Tahap 3 dulu.")

    print("=" * 78)
    print(f"TAHAP 4: EKSTRAKSI LAPISAN 2 BERJANGKAR — {args.llm_model.upper()}")
    print(f"Ollama Host : {ollama_host}")
    print(f"LLM Model   : {args.llm_model} (think_false={use_think_false})")
    print(f"Concurrency : {args.concurrency}")
    print(f"Jumlah Dok  : {len(doc_dirs)}")
    print("=" * 78, flush=True)

    async with httpx.AsyncClient(timeout=15.0) as ping_client:
        r = await ping_client.get(f"{ollama_host}/api/version")
        r.raise_for_status()
        print(f"[OK] Terhubung ke Ollama ({r.json().get('version', 'unknown')}) di {ollama_host}", flush=True)

    t_all = time.time()
    ringkasan: List[Dict[str, Any]] = []

    for doc_dir in doc_dirs:
        doc_folder = doc_dir.name
        chunks_all = json.loads((doc_dir / "chunks_berjangkar.json").read_text(encoding="utf-8"))
        sub_chunks = [c for c in chunks_all if c.get("lapisan2")]
        if args.limit and args.limit > 0:
            sub_chunks = sub_chunks[: args.limit]

        out_dir = hasil_root / doc_folder
        out_dir.mkdir(parents=True, exist_ok=True)
        ckpt_path = out_dir / "extracted_l2_checkpoint.jsonl"
        if args.reset_checkpoint and ckpt_path.exists():
            ckpt_path.unlink()

        cached = load_checkpoint(ckpt_path)

        print("\n" + "=" * 78)
        print(f"[DOKUMEN L2] {doc_folder} ({len(sub_chunks)} chunks berjangkar) | Checkpoint: {len(cached)}/{len(sub_chunks)}")
        print("=" * 78, flush=True)

        t_doc = time.time()
        sem = asyncio.Semaphore(args.concurrency)
        ckpt_lock = asyncio.Lock()

        pending = []
        async with httpx.AsyncClient(timeout=240.0) as client:
            for i, chunk in enumerate(sub_chunks):
                if chunk["chunk_id"] in cached:
                    continue
                pending.append(
                    extract_single_chunk(
                        idx=i,
                        total=len(sub_chunks),
                        chunk=chunk,
                        sem=sem,
                        client=client,
                        ollama_host=ollama_host,
                        llm_model=args.llm_model,
                        num_predict=args.num_predict,
                        use_think_false=use_think_false,
                        ckpt_path=ckpt_path,
                        ckpt_lock=ckpt_lock,
                    )
                )
            if pending:
                new_recs = await asyncio.gather(*pending)
                for rec in new_recs:
                    cached[rec["chunk_id"]] = rec

        n_nodes, n_edges = build_l2_graphs(sub_chunks, cached, out_dir)
        dur = round(time.time() - t_doc, 2)
        summary = {
            "timestamp": datetime.now().isoformat(),
            "dokumen": doc_folder,
            "llm_model": args.llm_model,
            "chunks_l2": len(sub_chunks),
            "l2_nodes": n_nodes,
            "l2_edges": n_edges,
            "duration_seconds": dur,
        }
        (out_dir / "l2_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        ringkasan.append(summary)
        print(f"[SELESAI L2] {doc_folder}: {n_nodes} Nodes | {n_edges} Edges ({dur/60:.2f} menit)", flush=True)

    (hasil_root / "ringkasan_lapisan2.json").write_text(
        json.dumps(ringkasan, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n" + "=" * 78)
    print(f"TAHAP 4 SELESAI DALAM {(time.time() - t_all)/60:.2f} MENIT!")
    print("=" * 78, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tahap 4: Ekstraksi Lapisan 2 Berjangkar (Gemma 3:12B)")
    parser.add_argument("--ollama-host", type=str, default=os.getenv("OLLAMA_HOST", "http://127.0.0.1:11437"))
    parser.add_argument("--llm-model", type=str, default=os.getenv("OLLAMA_MODEL", "gemma3:12b"))
    parser.add_argument("--concurrency", type=int, default=int(os.getenv("CONCURRENCY", "8")))
    parser.add_argument("--num-predict", type=int, default=int(os.getenv("NUM_PREDICT", "3072")))
    parser.add_argument("--doc", type=str, default=None)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--reset-checkpoint", action="store_true")
    args = parser.parse_args()
    asyncio.run(run_stage4(args))


if __name__ == "__main__":
    main()
