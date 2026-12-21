#!/usr/bin/env bash
# ==============================================================================
# Slurm Job Script: Ekstraksi Batch MinerU v4 Dokumen Regulasi
# File         : run_mineru_extract.sbatch
# Version      : 0.1.0
# Author       : Chandra Supriatna
# Description  : Menjalankan ekstraksi batch PDF regulasi menggunakan MinerU v4
#                pada GPU Cluster BRIN Mahameru-AI (partisi a100-short)
# Changelog    :
#   - v0.1.0 (21-12-2026): Inisialisasi job SLURM ekstraksi batch MinerU v4.
# ==============================================================================
#SBATCH --job-name=mineru_regulasi
#SBATCH --partition=a100-short
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=100G
#SBATCH --gres=gpu:1
#SBATCH --time=02:00:00
#SBATCH --output=logs/mineru_%j.log
#SBATCH --error=logs/mineru_%j.err

set -euo pipefail

echo "=================================================================="
echo "Job ID         : ${SLURM_JOB_ID:-local}"
echo "Compute Node   : $(hostname)"
echo "Start Time     : $(date)"
echo "CUDA Devices   : ${CUDA_VISIBLE_DEVICES:-unset}"
echo "=================================================================="

# 1. Pindah ke folder Ekstraksi_mineru/proses/
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK_DIR="${SLURM_SUBMIT_DIR:-$SCRIPT_DIR}"
cd "$WORK_DIR"
mkdir -p logs

echo "Direktori Kerja: $(pwd)"

# 2. Muat Environment Conda `minirag`
CONDA_DIR="$HOME/miniconda3"
if [ -d "$CONDA_DIR" ]; then
    # shellcheck disable=SC1091
    source "$CONDA_DIR/etc/profile.d/conda.sh"
    conda activate minirag
else
    echo "[ERROR] Conda di $CONDA_DIR tidak ditemukan."
    exit 1
fi

echo "Python: $(which python)"
nvidia-smi || true

# Pastikan mineru dan pymupdf terpasang
pip show mineru >/dev/null 2>&1 || pip install "mineru[core]>=4.0.0" pymupdf

# 3. Jalankan ekstraksi batch semua PDF di ../../Dokumen_regulasi/
python extract_mineru.py --skip-if-exists

echo "=================================================================="
echo "Selesai: $(date)"
echo "Hasil tersimpan per folder di: $(cd ../hasil && pwd)"
echo "=================================================================="
