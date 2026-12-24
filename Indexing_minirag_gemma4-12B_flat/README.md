# Indexing MiniRAG Flat (Gemma 4:12B + BGE-M3)

Folder ini berisi proses dan hasil indexing **MiniRAG Flat (1 lapis)** untuk seluruh 6 dokumen regulasi (645 chunks dari `../Chunking_universal/hasil/*/chunks.json`), mengacu pada arsitektur `5_minirag_chandra_v2.1`:
- **LLM Ekstraksi:** `gemma4:12b` (`think: false`, `temperature: 0.0`, Prompt v2.2.0)
- **Embedding:** `bge-m3:latest` (1024-dim)
- **Normalisasi:** Multi-dokumen (`normalisasi_entitas.py` — setiap pasal menjaga nama regulasi agar tidak bertabrakan antar-UU/Permen)
- **Checkpoint otomatis:** `extracted_chunks_checkpoint.jsonl` (bisa lanjut otomatis jika terputus)

## Struktur Folder

```text
Indexing_minirag_gemma4-12B_flat/
├── proses/
│   ├── index_flat_gemma4.py     # Skrip utama indexing flat 6 regulasi
│   ├── normalisasi_entitas.py   # Canonical naming & deduplikasi graf multi-dokumen
│   └── prompt_id_revisi.py      # Prompt ekstraksi entitas/relasi hukum v2.2.0
└── hasil/
    └── storage_flat_gemma4/
        ├── extracted_chunks_checkpoint.jsonl
        ├── graph_chunk_entity_relation.graphml
        ├── kv_store_text_chunks.json
        ├── vdb_entities.json
        ├── vdb_chunks.json
        └── indexing_summary.json
```

## Cara Menjalankan di HPC BRIN (dengan Standby A100 Aktif)

Karena `run_cluster_a100.sbatch` sudah menjalankan Ollama di `http://a100:11437` (`OLLAMA_NUM_PARALLEL=8`), kamu bisa menjalankan indexing langsung dari login node `mahoni01` (atau via `srun --jobid=<JOBID> --overlap`):

```bash
cd ~/eksperimen-minirag-ragas
source ~/miniconda3/etc/profile.d/conda.sh
conda activate minirag

# Jalankan di background dengan nohup + log agar aman jika SSH putus
nohup python Indexing_minirag_gemma4-12B_flat/proses/index_flat_gemma4.py \
  --ollama-host http://a100:11437 \
  --concurrency 8 \
  > Indexing_minirag_gemma4-12B_flat/hasil/indexing_flat.log 2>&1 &

# Pantau progres realtime
tail -f Indexing_minirag_gemma4-12B_flat/hasil/indexing_flat.log
```
