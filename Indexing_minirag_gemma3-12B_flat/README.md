# Indexing MiniRAG Flat (Gemma 3:12B + BGE-M3)

Folder ini berisi proses dan hasil indexing **MiniRAG Flat (1 lapis)** untuk seluruh 6 dokumen regulasi (645 chunks dari `../Chunking_universal/hasil/*/chunks.json`), identik dengan versi Gemma 4 agar komparasi *apple-to-apple*:
- **LLM Ekstraksi:** `gemma3:12b` (`temperature: 0.0`, Prompt v2.2.0, tanpa parameter `think`)
- **Embedding:** `bge-m3:latest` (1024-dim)
- **Normalisasi:** Multi-dokumen (`normalisasi_entitas.py`)
- **Checkpoint otomatis:** `extracted_chunks_checkpoint.jsonl`

## Struktur Folder

```text
Indexing_minirag_gemma3-12B_flat/
├── proses/
│   ├── index_flat_gemma3.py     # Skrip utama indexing flat 6 regulasi (Gemma 3:12B)
│   ├── normalisasi_entitas.py   # Canonical naming & deduplikasi graf multi-dokumen
│   └── prompt_id_revisi.py      # Prompt ekstraksi entitas/relasi hukum v2.2.0
└── hasil/
    └── storage_flat_gemma3/
        ├── extracted_chunks_checkpoint.jsonl
        ├── graph_chunk_entity_relation.graphml
        ├── kv_store_text_chunks.json
        ├── vdb_entities.json
        ├── vdb_chunks.json
        └── indexing_summary.json
```

## Cara Menjalankan di HPC BRIN (setelah indexing Gemma 4 selesai)

```bash
cd ~/eksperimen-minirag-ragas
source ~/miniconda3/etc/profile.d/conda.sh
conda activate minirag

nohup python -u Indexing_minirag_gemma3-12B_flat/proses/index_flat_gemma3.py \
  --ollama-host http://a100:11437 \
  --concurrency 8 \
  > Indexing_minirag_gemma3-12B_flat/hasil/indexing_flat_gemma3.log 2>&1 &

tail -f Indexing_minirag_gemma3-12B_flat/hasil/indexing_flat_gemma3.log
```
