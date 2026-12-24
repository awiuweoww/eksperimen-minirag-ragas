#!/usr/bin/env python3
# ==============================================================================
# Script Python: Pembangun Deterministik Graf Lapisan 1 & Injeksi Jangkar Chunk
# File         : lapisan1_builder.py
# Version      : 0.3.2
# Author       : Chandra Supriatna
# Description  : Adaptasi standalone dari chatbot-regulasi-id (v0.3.2).
#                Mengonstruksi Peraturan, Pasal (Work), VersiPasal (Expression),
#                PeristiwaPerubahan, derivasi silsilah versi, dan JangkarHelper.
# ==============================================================================

import collections
import json
import logging
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

from schema_manager import (
    AYAT_PATTERN,
    ANGKA_PREFIX_PATTERN,
    HEADING_PATTERN,
    ROMAN_NUMERALS,
    GenericLegislativeParser,
    RegulatorySchemaManager,
    date_day_before,
    normalize_text_spacing,
)

logger = logging.getLogger(__name__)

# Pola pembagian segmen header chunk
TANPA_NORMA_PATTERN = re.compile(
    r"(?i)^(penjelasan\s+umum|pembukaan|mengingat|menimbang|memutuskan|menetapkan|ketentuan\s+penutup|ketentuan\s+peralihan)"
)
SEG_PATTERN = re.compile(
    r"^(Penjelasan\s+)?Pasal\s+(\d+[A-Z]?)"
    r"(?:\s+ayat\s+\((\d+[a-z]?)\)(?:\s*-\s*\((\d+[a-z]?)\))?)?"
    r"(?:\s+angka\s+(\d+)(?:\s*-\s*(\d+))?)?"
    r"(?:\s*\((lanjutan)\))?$",
    re.IGNORECASE,
)


def natural_sort_key(s: Any) -> Tuple[int, str]:
    """Kunci pengurutan alami untuk nomor pasal atau ayat (e.g. '10' setelah '2')."""
    m = re.match(r"^(\d+)(.*)$", str(s).strip())
    if m:
        return int(m.group(1)), m.group(2)
    return 999999, str(s)


class JangkarHelper:
    """Helper pencocokan jangkar Lapisan 1 untuk injeksi kepala chunk secara dinamis."""

    def __init__(self, l1_data: Dict[str, Any], induk: str) -> None:
        self.nodes = {n["id"]: n for n in l1_data.get("nodes", [])}
        self.induk = induk

    @classmethod
    def resolve_induk_for_sumber(cls, l1_data: Dict[str, Any], sumber_id: str) -> str:
        """Menentukan ELI induk klaster untuk suatu peraturan sumber dari simpul VersiPasal/relasi L1."""
        # Prioritas 1: cari langsung dari VersiPasal yang ditetapkan oleh sumber_id
        for n in l1_data.get("nodes", []):
            if n.get("kelas") == "VersiPasal" and (
                n.get("sumber") == sumber_id or str(n.get("id", "")).endswith("@" + sumber_id)
            ):
                nid = str(n.get("id", ""))
                if "/pasal/" in nid:
                    return nid.split("/pasal/", 1)[0]
        # Prioritas 2: telusuri rantai relasi 'mengubah' di edges L1
        edges = l1_data.get("edges", [])
        curr = sumber_id
        visited: Set[str] = {curr}
        for _ in range(10):
            targets = [
                e.get("ke")
                for e in edges
                if e.get("dari") == curr and e.get("relasi") == "mengubah" and e.get("ke")
            ]
            if len(targets) != 1 or targets[0] in visited:
                break
            curr = str(targets[0])
            visited.add(curr)
        return curr

    def label(self, nid: str) -> str:
        return self.nodes.get(nid, {}).get("label", nid)

    def versi(
        self, sumber: str, nomor: str, ayat: Optional[str] = None, angka: Optional[str] = None
    ) -> Optional[str]:
        w = f"{self.induk}/pasal/{nomor}" + (f"/ayat/{ayat}" if ayat else "") + (f"/angka/{angka}" if angka else "")
        v = f"{w}@{sumber}"
        if v in self.nodes:
            return v
        if sumber == self.induk and w in self.nodes:
            return w
        return None

    def sub(self, sumber: str, nomor: str, kind: str) -> List[str]:
        pre = f"{self.induk}/pasal/{nomor}/{kind}/"
        candidates = {
            k[len(pre) :].split("@")[0]
            for k in self.nodes
            if k.startswith(pre) and k.endswith("@" + sumber)
        }
        if not candidates and sumber == self.induk:
            candidates = {k[len(pre) :] for k in self.nodes if k.startswith(pre) and "@" not in k}
        return sorted(candidates, key=natural_sort_key)

    def dihapus(self, nomor: str) -> bool:
        w = self.nodes.get(f"{self.induk}/pasal/{nomor}")
        return bool(w and str(w.get("dihapus")).lower() in ("true", "1"))

    @classmethod
    def segments(cls, header: str) -> Optional[List[Dict[str, Any]]]:
        body = header.rsplit(" | ", 1)[-1] if " | " in header else header
        if TANPA_NORMA_PATTERN.match(body.strip()):
            return None
        out: List[Dict[str, Any]] = []
        penjelasan = body.startswith("Penjelasan")
        for s in body.split(", "):
            s = s.strip()
            if penjelasan and not s.startswith("Penjelasan"):
                s = "Penjelasan " + s
            m = SEG_PATTERN.match(s)
            if m:
                out.append(
                    dict(
                        penjelasan=bool(m.group(1)),
                        nomor=m.group(2).upper(),
                        a_lo=m.group(3),
                        a_hi=m.group(4) or m.group(3),
                        n_lo=m.group(5),
                        n_hi=m.group(6) or m.group(5),
                        lanjutan=bool(m.group(7)),
                    )
                )
        return out or None

    def anchors_for(self, seg: Dict[str, Any], sumber: str, ringkas: bool) -> List[Tuple[str, str]]:
        nomor = seg["nomor"]
        if self.dihapus(nomor) and not self.versi(sumber, nomor):
            return [(f"{self.label(f'{self.induk}/pasal/{nomor}')} (dihapus)", f"{self.induk}/pasal/{nomor}")]
        pasal_v = self.versi(sumber, nomor)
        if seg["penjelasan"] or ringkas:
            return (
                [("Penjelasan " + self.label(pasal_v) if seg["penjelasan"] else self.label(pasal_v), pasal_v)]
                if pasal_v
                else []
            )

        res: List[Tuple[str, str]] = []
        ayat_candidates = self.sub(sumber, nomor, "ayat")
        for a in ayat_candidates:
            if seg["a_lo"] is None or natural_sort_key(seg["a_lo"]) <= natural_sort_key(a) <= natural_sort_key(seg["a_hi"]):
                v = self.versi(sumber, nomor, ayat=a)
                if v:
                    res.append((self.label(v), v))

        angka_candidates = self.sub(sumber, nomor, "angka")
        for n in angka_candidates:
            if seg["n_lo"] is None or natural_sort_key(seg["n_lo"]) <= natural_sort_key(n) <= natural_sort_key(seg["n_hi"]):
                v = self.versi(sumber, nomor, angka=n)
                if v:
                    res.append((self.label(v), v))

        if not res and pasal_v:
            res.insert(0, (self.label(pasal_v), pasal_v))
        return res


class Lapisan1Builder:
    """Builder deterministik Graf Lapisan 1: silsilah waktu, versi pasal, dan peristiwa amandemen."""

    def __init__(
        self,
        meta: Dict[str, Any],
        induk: Optional[str] = None,
        schema_mgr: Optional[RegulatorySchemaManager] = None,
    ) -> None:
        self.G = nx.MultiDiGraph()
        self.schema = schema_mgr or RegulatorySchemaManager.get_instance()
        self.parser = GenericLegislativeParser(self.schema)
        self.meta = {p["id"]: p for p in meta.get("peraturan", [])}
        # Simpan forced induk HANYA bila pemanggil secara eksplisit mengunci satu klaster tunggal
        self._forced_induk: Optional[str] = induk if (induk and induk in self.meta) else None

        # Default induk fallback (untuk kompatibilitas pemanggil yang membaca atribut self.induk)
        if self._forced_induk:
            self.induk = self._forced_induk
        elif self.meta:
            target_induk = None
            for p in self.meta.values():
                relasi = p.get("relasi", {})
                for target in relasi.get("mengubah", []):
                    target_id = target.get("id") if isinstance(target, dict) else target
                    if target_id in self.meta:
                        target_induk = target_id
                        break
                if target_induk:
                    break

            if target_induk:
                self.induk = target_induk
            else:
                self.induk = min(self.meta.values(), key=lambda p: (p.get("tahun") or 9999, p["id"]))["id"]
        else:
            self.induk = "regulasi_induk"

        self.alias = self._induk_alias(self.induk)
        self.issues: List[str] = []

        # Tambahkan simpul Peraturan
        for p in meta.get("peraturan", []):
            props = {
                k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
                for k, v in p.items()
                if k not in ("relasi", "relasi_manual") and not k.startswith("_") and v is not None
            }
            self.node(p["id"], "Peraturan", **props)

        # Tambahkan edge relasi antar-peraturan dari metadata BPK
        for p in meta.get("peraturan", []):
            for blok, src in (("relasi", "bpk"), ("relasi_manual", "manual")):
                for rel, targets in (p.get(blok) or {}).items():
                    for t in targets:
                        tid = t["id"] if isinstance(t, dict) else t
                        extra = (
                            {k: (", ".join(v) if isinstance(v, list) else v) for k, v in t.items() if k != "id"}
                            if isinstance(t, dict)
                            else {}
                        )
                        if tid not in self.G:
                            self.node(tid, "Peraturan", label=tid, status_verifikasi="perlu_cek")
                        self.edge(p["id"], tid, rel, sumber=src, **extra)

        # Tambahkan simpul Putusan dan Amar Uji Materi
        for d in meta.get("putusan", []):
            self.node(d["id"], "PutusanPengadilan", label=d["label"], lembaga=d.get("lembaga"))
            for k, t in enumerate(d.get("menguji", []), 1):
                t_dict = t if isinstance(t, dict) else {"id": t}
                self.edge(d["id"], t_dict["id"], "menguji", sumber="bpk")
                if t_dict.get("sasaran") or t_dict.get("jenis_amar"):
                    bid = f"{d['id']}/amar/{k}"
                    self.node(
                        bid,
                        "ButirAmar",
                        label=f"{d['label']} amar {k}",
                        putusan=d["id"],
                        nomor=str(k),
                        sasaran_teks=t_dict.get("sasaran"),
                        jenis_amar=t_dict.get("jenis_amar"),
                        tafsir=t_dict.get("tafsir"),
                        peraturan_diuji=t_dict["id"],
                    )
                    self.edge(d["id"], bid, "memuat_amar", sumber="bpk")

        self.add_inverses()

    def node(self, nid: str, kelas: str, **attrs: Any) -> str:
        if nid in self.G:
            self.G.nodes[nid].update({k: v for k, v in attrs.items() if v is not None})
        else:
            self.G.add_node(nid, kelas=kelas, **{k: v for k, v in attrs.items() if v is not None})
        return nid

    def edge(self, a: str, b: str, rel: str, **attrs: Any) -> None:
        for _, t, d in self.G.out_edges(a, data=True):
            if t == b and d.get("relasi") == rel:
                return
        self.G.add_edge(a, b, relasi=rel, **{k: v for k, v in attrs.items() if v is not None})

    def add_inverses(self) -> None:
        inverses = self.schema.inverses
        for a, b, d in list(self.G.edges(data=True)):
            r = d.get("relasi")
            if r in inverses:
                inv_r = inverses[r]
                had = any(t == a and dd.get("relasi") == inv_r for _, t, dd in self.G.out_edges(b, data=True))
                if not had:
                    keep = {k: d[k] for k in ("catatan", "berlaku") if k in d}
                    self.edge(b, a, inv_r, sumber="turunan", **keep)

    def _induk_alias(self, induk_id: str) -> str:
        """Mengembalikan label ringkas peraturan induk untuk konstruksi label simpul Pasal."""
        m = self.meta.get(induk_id, {})
        if m.get("induk_alias"):
            return str(m["induk_alias"])
        if m.get("label"):
            return str(m["label"])
        # Format ELI fallback (mis. uu/2004/31 -> UU 31/2004)
        parts = str(induk_id).split("/")
        if len(parts) == 3:
            return f"{parts[0].upper()} {parts[2]}/{parts[1]}"
        return str(induk_id or "UU Induk")

    def _mengubah_targets(self, sumber: str) -> List[str]:
        """Mengembalikan daftar ELI target relasi 'mengubah' milik suatu peraturan."""
        raw = (self.meta.get(sumber, {}).get("relasi") or {}).get("mengubah", [])
        targets: List[str] = []
        for t in raw:
            tid = t.get("id") if isinstance(t, dict) else t
            if tid and tid != sumber and tid not in targets:
                targets.append(str(tid))
        for _, t, d in self.G.out_edges(sumber, data=True):
            if d.get("relasi") == "mengubah" and t != sumber and t not in targets:
                targets.append(str(t))
        return targets

    def _resolve_cluster_induk(self, sumber: str) -> str:
        """Menentukan ELI induk klaster untuk suatu peraturan (mengikuti judul 'Perubahan atas UU X/Y' atau rantai 'mengubah')."""
        if self._forced_induk:
            return self._forced_induk
        curr = sumber
        visited: Set[str] = {curr}
        for _ in range(10):
            # Jika label peraturan secara eksplisit menyatakan "Perubahan [Ke-N] atas UU Nomor X Tahun Y", pakai uu/Y/X
            lbl_curr = str(self.meta.get(curr, {}).get("label") or "")
            m_atas = re.search(
                r"perubahan(?:\s+\w+)?\s+atas\s+undang[\s-]+undang\s+(?:nomor|no\.?)\s+(\d+)\s+tahun\s+(\d{4})",
                lbl_curr,
                re.I,
            )
            if m_atas:
                cand_root = f"uu/{m_atas.group(2)}/{m_atas.group(1)}"
                if cand_root not in visited:
                    curr = cand_root
                    visited.add(curr)
                    continue

            targets = self._mengubah_targets(curr)
            if not targets:
                break
            # Jika omnibus (banyak target tanpa judul "Perubahan atas UU X/Y"), parse_amending menangani per-target
            if len(targets) > 1:
                break
            nxt = targets[0]
            if nxt in visited:
                break
            curr = nxt
            visited.add(curr)
        return curr

    def work(
        self,
        nomor: str,
        ayat: Optional[str] = None,
        angka: Optional[str] = None,
        huruf: Optional[str] = None,
        induk_id: Optional[str] = None,
    ) -> str:
        eff_induk = induk_id or self.induk
        eff_alias = self._induk_alias(eff_induk)
        if eff_induk not in self.G:
            self.node(eff_induk, "Peraturan", label=eff_alias)

        wid = self.schema.format_pasal_id(eff_induk, nomor, ayat=ayat, huruf=huruf, angka=angka)

        label_parts = [f"Pasal {nomor}"]
        if ayat:
            label_parts.append(f"ayat ({ayat})")
        if huruf:
            label_parts.append(f"huruf {huruf}")
        if angka:
            label_parts.append(f"angka {angka}")
        label_parts.append(eff_alias)
        wlab = " ".join(label_parts)

        self.node(wid, "Pasal", label=wlab, induk=eff_induk, nomor=nomor, ayat=ayat, angka=angka, huruf=huruf)
        if ayat or angka or huruf:
            parent = self.work(nomor, induk_id=eff_induk)
            self.edge(wid, parent, "bagian_dari_pasal", sumber="parser")
        else:
            self.edge(eff_induk, wid, "memuat_pasal", sumber="parser")
        return wid

    def penetap(self, sumber: str) -> Optional[str]:
        for _, t, d in self.G.out_edges(sumber, data=True):
            if d.get("relasi") == "ditetapkan_dengan":
                return t
        return None

    def version(self, wid: str, sumber: str, jenis: str, teks: str) -> str:
        vid = self.schema.format_versi_pasal_id(wid, sumber)
        base = self.G.nodes[wid]["label"]
        lab = f"{base} versi {self.meta.get(sumber, {}).get('label', sumber)}"
        alias = None
        u = self.penetap(sumber)
        if u:
            alias = lab
            lab = f"{base} versi {self.meta.get(u, {}).get('label', u)}"
        self.node(
            vid,
            "VersiPasal",
            label=lab,
            alias_label=alias,
            pasal=wid,
            sumber=sumber,
            jenis=jenis,
            teks=teks,
            berlaku_sejak=self.meta.get(sumber, {}).get("tanggal_berlaku"),
            status_verifikasi="otomatis",
        )
        self.edge(vid, wid, "versi_dari", sumber="parser")
        self.edge(sumber, vid, "menetapkan_versi", sumber="parser")
        return vid

    def references(self, vid: str, nomor: str, teks: str, induk_id: Optional[str] = None) -> None:
        pidana = "dipidana" in teks
        # Rujukan ke pasal lain dalam klaster induk yang sama
        for m in re.finditer(
            r"sebagaimana\s+dimaksud\s+dalam\s+Pasal\s+(\d+[A-Z]?)(?:\s+ayat\s+\((\d+[a-z]?)\))?(?:\s+huruf\s+([a-z]))?",
            teks,
            re.IGNORECASE,
        ):
            tgt = self.work(m.group(1).upper(), m.group(2), None, m.group(3), induk_id=induk_id)
            self.edge(vid, tgt, "merujuk", sumber="parser", jenis="sanksi_atas_norma" if pidana else "norma")
        # Rujukan ke ayat pada pasal yang sama
        for m in re.finditer(r"sebagaimana\s+dimaksud\s+pada\s+ayat\s+\((\d+[a-z]?)\)", teks, re.IGNORECASE):
            tgt = self.work(nomor, m.group(1), induk_id=induk_id)
            self.edge(vid, tgt, "merujuk", sumber="parser", jenis="norma")

    def parse_base_regulation(
        self, sumber: str, path: Path | str, induk_id: Optional[str] = None
    ) -> Dict[str, int]:
        """Memparsing naskah peraturan induk menjadi simpul VersiPasal awal (jenis='asli').

        Berlaku agnostik untuk setiap UU induk agar rantai silsilah (asli -> perubahan)
        dan atribut berlaku_sampai terbentuk lengkap di graf per klaster regulasi.
        """
        paras = self.parser.clean_paragraphs(path)
        if not paras:
            return {}

        eff_induk = induk_id or self._resolve_cluster_induk(sumber)
        stats: Dict[str, int] = collections.Counter()
        current_pasal: Optional[str] = None
        buf: collections.OrderedDict[str, List[str]] = collections.OrderedDict()

        for p in paras:
            if re.match(r"^(?:PENJELASAN|Agar\s+setiap\s+orang)\b", p, re.IGNORECASE):
                break
            h = HEADING_PATTERN.match(p)
            if h and h.group(1).upper() not in ROMAN_NUMERALS:
                current_pasal = h.group(1).upper()
                buf.setdefault(current_pasal, [])
                continue
            if current_pasal:
                buf[current_pasal].append(p)

        # Dukungan UU Penetapan Perpu menjadi UU (batang tubuh hanya 1-3 pasal pengesahan,
        # sementara seluruh pasal substansi berada di blok LAMPIRAN Perpu sebelum PENJELASAN Lampiran)
        if len(buf) <= 3:
            lamp_idx = next(
                (idx for idx, p in enumerate(paras) if re.match(r"^LAMPIRAN\b", p, re.IGNORECASE)),
                None,
            )
            if lamp_idx is not None:
                buf_lamp: collections.OrderedDict[str, List[str]] = collections.OrderedDict()
                cur_lamp: Optional[str] = None
                for p in paras[lamp_idx + 1 :]:
                    if re.match(r"^(?:PENJELASAN|Agar\s+setiap\s+orang)\b", p, re.IGNORECASE):
                        if cur_lamp:
                            break
                        continue
                    h = HEADING_PATTERN.match(p)
                    if h and h.group(1).upper() not in ROMAN_NUMERALS:
                        cur_lamp = h.group(1).upper()
                        buf_lamp.setdefault(cur_lamp, [])
                        continue
                    if cur_lamp:
                        buf_lamp[cur_lamp].append(p)
                if len(buf_lamp) > len(buf):
                    buf = buf_lamp

        for nomor, lines in buf.items():
            if not lines:
                continue
            w = self.work(nomor, induk_id=eff_induk)
            full_text = " ".join(lines)
            v = self.version(w, sumber, "asli", full_text)
            self.references(v, nomor, full_text, induk_id=eff_induk)
            stats["versi_pasal"] += 1

            for ln in lines:
                a = AYAT_PATTERN.match(ln)
                d = ANGKA_PREFIX_PATTERN.match(ln) if nomor == "1" else None
                if a:
                    va = self.version(self.work(nomor, ayat=a.group(1), induk_id=eff_induk), sumber, "asli", ln)
                    self.edge(va, v, "bagian_dari_versi", sumber="parser")
                    self.references(va, nomor, ln, induk_id=eff_induk)
                    stats["versi_ayat"] += 1
                elif d and d.group(1):
                    vd = self.version(self.work(nomor, angka=d.group(1), induk_id=eff_induk), sumber, "asli", ln)
                    self.edge(vd, v, "bagian_dari_versi", sumber="parser")
                    stats["versi_angka"] += 1

        return dict(stats)

    def _apply_amendment_events(
        self,
        sumber: str,
        eff_induk: str,
        pasal_pengubah: str,
        events: List[Dict[str, Any]],
        stats: Dict[str, int],
    ) -> None:
        """Menerapkan daftar PeristiwaPerubahan hasil parser ke simpul Pasal/VersiPasal pada klaster eff_induk."""
        for ev in events:
            eid = ev["id"]
            kind = ev["jenis"]
            targets = ev["sasaran"]
            angka_def = ev.get("angka_def") or []
            works = [self.work(t, induk_id=eff_induk) for t in targets]
            u = self.penetap(sumber)
            alias_id = f"{u}/lampiran/{pasal_pengubah.replace(' ', '/').lower()}/angka/{ev['angka']}" if u else None

            self.node(
                eid,
                "PeristiwaPerubahan",
                label=f"{self.meta.get(sumber, {}).get('label', sumber)} {pasal_pengubah} angka {ev['angka']}",
                pengubah=sumber,
                pasal_pengubah=pasal_pengubah,
                angka=str(ev["angka"]),
                jenis=kind,
                kalimat=ev["kalimat"],
                alias_id=alias_id,
            )
            self.edge(eid, sumber, "bagian_dari", sumber="parser")
            for w in works:
                self.edge(eid, w, "menyasar", sumber="parser")

            stats[kind] += 1
            if kind == "hapus":
                for w in works:
                    self.edge(sumber, w, "menghapus_pasal", sumber="parser")
                    self.G.nodes[w]["dihapus"] = True
                continue

            for nomor, lines in ev.get("rumusan_pasal", {}).items():
                jenis_str = "diubah" if kind == "ubah" else "disisipkan"
                w = self.work(nomor, induk_id=eff_induk)
                self.edge(eid, w, "menyasar", sumber="parser")
                full_text = " ".join(lines)
                v = self.version(w, sumber, jenis_str, full_text)
                self.edge(eid, v, "menghasilkan_versi", sumber="parser")
                self.references(v, nomor, full_text, induk_id=eff_induk)
                stats["versi_pasal"] += 1

                for ln in lines:
                    a = AYAT_PATTERN.match(ln)
                    d = ANGKA_PREFIX_PATTERN.match(ln) if nomor == "1" else None
                    if a:
                        va = self.version(
                            self.work(nomor, ayat=a.group(1), induk_id=eff_induk), sumber, jenis_str, ln
                        )
                        self.edge(eid, va, "menghasilkan_versi", sumber="parser")
                        self.edge(va, v, "bagian_dari_versi", sumber="parser")
                        self.references(va, nomor, ln, induk_id=eff_induk)
                        stats["versi_ayat"] += 1
                    elif d and d.group(1) and (not angka_def or d.group(1) in angka_def):
                        vd = self.version(
                            self.work(nomor, angka=d.group(1), induk_id=eff_induk), sumber, jenis_str, ln
                        )
                        self.edge(eid, vd, "menghasilkan_versi", sumber="parser")
                        self.edge(vd, v, "bagian_dari_versi", sumber="parser")
                        stats["versi_angka"] += 1

    def parse_amending(self, sumber: str, path: Path | str) -> Dict[str, int]:
        """Parsing naskah peraturan amandemen secara dinamis dan agnostik regulasi (mendukung multi-induk)."""
        paras = self.parser.clean_paragraphs(path)
        if not paras:
            return {}

        meta_sumber = self.meta.get(sumber, {})
        jenis_perubahan = meta_sumber.get("jenis_perubahan", "perubahan")
        stats: Dict[str, int] = collections.Counter()

        # Resolusi otomatis klaster perubahan omnibus untuk setiap target induk di korpus
        if jenis_perubahan == "omnibus" or bool(meta_sumber.get("pasal_pengubah")):
            raw_targets = self._mengubah_targets(sumber)
            if self._forced_induk:
                target_induks = [self._forced_induk]
            else:
                # Prioritaskan target yang ada di korpus metadata; jika tidak ada, gunakan semua target mengubah
                in_meta = [self._resolve_cluster_induk(t) for t in raw_targets if t in self.meta]
                target_induks = list(dict.fromkeys(in_meta or [self._resolve_cluster_induk(t) for t in raw_targets]))
                if not target_induks:
                    target_induks = [sumber]

            for t_induk in target_induks:
                meta_induk = self.meta.get(t_induk, {})
                pasal_pengubah = (meta_sumber.get("pasal_pengubah") or {}).get(t_induk) or "Pasal I"
                induk_no = meta_induk.get("nomor", "")
                induk_th = meta_induk.get("tahun", "")
                s_start, s_end, detected_pasal = self.parser.detect_omnibus_target_slice(
                    paras, induk_no, induk_th, meta_induk.get("label", "") or meta_induk.get("judul", "")
                )
                if not (meta_sumber.get("pasal_pengubah") or {}).get(t_induk) and detected_pasal:
                    pasal_pengubah = detected_pasal

                slice_paras = (
                    (paras[s_start:s_end] if s_end else paras[s_start:])
                    if s_start is not None
                    else (paras if len(target_induks) == 1 else [])
                )
                if not slice_paras:
                    continue
                events = self.parser.parse_amendment_paragraphs(
                    slice_paras, sumber_id=sumber, pasal_pengubah=pasal_pengubah
                )
                self._apply_amendment_events(sumber, t_induk, pasal_pengubah, events, stats)

            if not stats.get("versi_pasal"):
                return self.parse_base_regulation(sumber, path, induk_id=sumber)
            return dict(stats)

        # Peraturan perubahan biasa (1 klaster induk)
        eff_induk = self._resolve_cluster_induk(sumber)
        events = self.parser.parse_amendment_paragraphs(paras, sumber_id=sumber, pasal_pengubah="Pasal I")
        self._apply_amendment_events(sumber, eff_induk, "Pasal I", events, stats)
        if not stats.get("versi_pasal"):
            # Fallback jika format naskah tidak memakai pola "Pasal I angka ..." agar tetap punya VersiPasal
            return self.parse_base_regulation(sumber, path, induk_id=eff_induk)
        return dict(stats)

    def derive_versions(self) -> None:
        """Menghubungkan rantai silsilah waktu versi pasal dan status pencabutan secara deterministik."""
        by_work = collections.defaultdict(list)
        for n, d in self.G.nodes(data=True):
            if d.get("kelas") == "VersiPasal":
                by_work[d["pasal"]].append(n)

        for w, vs in by_work.items():
            vs.sort(key=lambda v: (self.G.nodes[v].get("berlaku_sejak") or "0000", v))
            for old, new in zip(vs, vs[1:]):
                self.edge(new, old, "menggantikan_versi", sumber="turunan")
                self.edge(old, new, "digantikan_oleh_versi", sumber="turunan")
                if self.G.nodes[new].get("berlaku_sejak"):
                    self.G.nodes[old]["berlaku_sampai"] = date_day_before(self.G.nodes[new]["berlaku_sejak"])

            # Tandai seluruh versi dari peraturan yang dicabut / berstatus Tidak Berlaku
            for vn in vs:
                src = self.G.nodes[vn].get("sumber", "")
                src_meta = self.meta.get(src, {})
                src_status = str(src_meta.get("status") or "").lower()
                pencabut = sorted(
                    (self.meta.get(r, {}).get("tanggal_berlaku", ""), r)
                    for _, r, d in self.G.out_edges(src, data=True)
                    if d.get("relasi") == "dicabut_dengan"
                )
                is_revoked = bool(pencabut) or ("tidak berlaku" in src_status) or ("dicabut" in src_status)
                if is_revoked:
                    self.G.nodes[vn]["sumber_dicabut"] = True
                    if pencabut and pencabut[0][0] and not self.G.nodes[vn].get("berlaku_sampai"):
                        tgl, r = pencabut[0]
                        self.G.nodes[vn]["berlaku_sampai"] = date_day_before(tgl)
                        self.G.nodes[vn]["status_verifikasi"] = "perlu_cek"
                    elif not self.G.nodes[vn].get("berlaku_sampai"):
                        self.G.nodes[vn]["berlaku_sampai"] = "dicabut"
                        self.G.nodes[vn]["status_verifikasi"] = "perlu_cek"

    def export(self, out_dir: Path) -> Tuple[int, int]:
        """Mengekspor graf ke format lapisan1.graphml, lapisan1.json, dan jangkar.json."""
        out_dir.mkdir(parents=True, exist_ok=True)
        H = nx.MultiDiGraph()
        for n, d in self.G.nodes(data=True):
            H.add_node(
                n,
                **{k: (v if isinstance(v, (str, int, float, bool)) else str(v)) for k, v in d.items() if v is not None},
            )
        for a, b, d in self.G.edges(data=True):
            H.add_edge(a, b, **{k: str(v) for k, v in d.items()})

        graphml_path = out_dir / "lapisan1.graphml"
        nx.write_graphml(H, str(graphml_path))

        data = {
            "nodes": [{"id": n, **d} for n, d in self.G.nodes(data=True)],
            "edges": [{"dari": a, "ke": b, **d} for a, b, d in self.G.edges(data=True)],
        }
        json_path = out_dir / "lapisan1.json"
        json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

        jangkar = {
            d["label"]: n
            for n, d in self.G.nodes(data=True)
            if d.get("kelas") in ("Pasal", "VersiPasal", "Peraturan")
        }
        jangkar.update({d["alias_label"]: n for n, d in self.G.nodes(data=True) if d.get("alias_label")})

        jangkar_path = out_dir / "jangkar.json"
        jangkar_path.write_text(json.dumps(jangkar, ensure_ascii=False, indent=2), encoding="utf-8")

        return len(self.G.nodes), len(self.G.edges)
