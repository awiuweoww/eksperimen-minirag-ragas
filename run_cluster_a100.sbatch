#!/usr/bin/env bash
# ==============================================================================
# Slurm Job Script: Standby GPU Services A100 (Ollama & Eksperimen MiniRAG)
# File         : run_cluster_a100.sbatch
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Mengalokasikan 1 GPU NVIDIA A100 (16 CPU, 100 GB RAM) pada partisi
#                a100-long (hingga 3 hari) dalam mode standby agar seluruh proses
#                (MinerU, Indexing MiniRAG, Inferensi, RAGAS) langsung berjalan.
# Changelog    :
#   - v0.1.0 (21-12-2026): Adaptasi dari chatbot-regulasi-id/run_cluster_a100.sbatch.
# ==============================================================================
#SBATCH --job-name=minirag-ragas-a100
#SBATCH --partition=a100-long
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=16
#SBATCH --mem=100G
#SBATCH --output=logs/gpu_a100_%j.out
#SBATCH --error=logs/gpu_a100_%j.err

set -euo pipefail

REPO_ROOT="${SLURM_SUBMIT_DIR:-$HOME/eksperimen-minirag-ragas}"
cd "${REPO_ROOT}"
mkdir -p logs

OLLAMA_PORT="${OLLAMA_PORT:-11437}"
OLLAMA_BIN="/home/csupriatna/projek-legal-rag/bin/ollama"
OLLAMA_MODELS_DIR="/home/csupriatna/projek-legal-rag/models"

echo "=================================================================="
echo "  Standby GPU A100 Aktif di Node : $(hostname)"
echo "  Job ID                         : ${SLURM_JOB_ID:-local}"
echo "  Partisi                        : ${SLURM_JOB_PARTITION:-a100-long}"
echo "  CUDA Visible Devices           : ${CUDA_VISIBLE_DEVICES:-unset}"
echo "  Mulai Pada                     : $(date '+%Y-%m-%d %H:%M:%S')"
echo "=================================================================="

nvidia-smi || true

cleanup() {
    echo "Menghentikan layanan Ollama di node $(hostname)..."
    pkill -u "$USER" -f "ollama serve" 2>/dev/null || true
    echo "Layanan GPU bersih."
    exit 0
}
trap cleanup SIGTERM SIGINT EXIT

# Nyalakan Ollama GPU Host (Port 11437 - Concurrency 8 untuk A100)
if [ -f "$OLLAMA_BIN" ]; then
    export OLLAMA_MODELS="$OLLAMA_MODELS_DIR"
    export OLLAMA_HOST="0.0.0.0:${OLLAMA_PORT}"
    export OLLAMA_CONTEXT_LENGTH=16384
    export OLLAMA_NUM_PARALLEL=8
    export OLLAMA_MAX_LOADED_MODELS=3
    export OLLAMA_KEEP_ALIVE=24h

    pkill -u "$USER" -f "$OLLAMA_BIN serve" 2>/dev/null || true
    sleep 1
    nohup "$OLLAMA_BIN" serve > "/tmp/ollama_${USER}_${SLURM_JOB_ID:-local}.log" 2>&1 &

    for i in {1..15}; do
        if curl -s "http://127.0.0.1:${OLLAMA_PORT}/api/version" >/dev/null 2>&1; then
            echo "[OK] Ollama GPU Host siap pada http://$(hostname):${OLLAMA_PORT} (${i}s)"
            break
        fi
        sleep 1
    done
else
    echo "[WARNING] Binary Ollama tidak ditemukan di $OLLAMA_BIN; hanya menahan alokasi GPU A100."
fi

echo "=================================================================="
echo "  GPU A100 STANDBY! Jalankan proses kapan saja dengan:"
echo "    srun --jobid=${SLURM_JOB_ID:-<JOBID>} --overlap bash -c \\"
echo "      \"source ~/miniconda3/etc/profile.d/conda.sh && conda activate minirag && python Ekstraksi_mineru/proses/extract_mineru.py\""
echo "=================================================================="

# Loop menjaga agar job GPU A100 terus standby melayani proses
while true; do
    sleep 60
done
