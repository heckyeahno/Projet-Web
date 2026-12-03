import csv
import io
import re
import tempfile
import warnings
import zipfile
from pathlib import Path

from Bio import BiopythonParserWarning, SeqIO
import insillyclo.gel

from .models import Simulation

_GEL_EXTS = {".svg", ".png"}
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_ORIGIN_RE = re.compile(r"ORIGIN\s*(.*?)//", re.S | re.I)


class GelError(Exception):
    """Erreur lors de la génération d'un gel via InSillyClo."""


def _read_db_order(zf: zipfile.ZipFile) -> list[str]:
    """Lit l'ordre des pID depuis DB_produced_plasmid.csv s'il est présent."""
    order: list[str] = []
    seen: set[str] = set()
    target = None
    for info in zf.infolist():
        if not info.is_dir() and Path(info.filename).name.lower() == "db_produced_plasmid.csv":
            target = info
            break
    if target is None:
        return order
    try:
        txt = zf.read(target).decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(txt), delimiter=";")
        if not reader.fieldnames:
            return order
        pid_col = next((f for f in reader.fieldnames if f.strip().lower() == "pid"), None)
        if not pid_col:
            return order
        for row in reader:
            pid = (row.get(pid_col) or "").strip()
            if pid and pid not in seen:
                seen.add(pid)
                order.append(pid)
    except (OSError, KeyError, RuntimeError, csv.Error):
        return []
    return order


def _is_gel_image_name(basename: str) -> bool:
    low = basename.lower()
    if Path(low).suffix not in _GEL_EXTS:
        return False
    stem = Path(low).stem
    return (
        stem == "digestion"
        or stem.startswith("digestion-")
        or stem == "pcr"
        or "-digestion" in stem
        or stem.endswith("-pcr")
    )


def _describe_global_gel(stem: str) -> tuple[str, str]:
    low = stem.lower()
    if low == "digestion":
        return "digestion", "Digestion globale (InSillyClo)"
    if low.startswith("digestion-"):
        enz = stem[len("digestion-"):]
        return "digestion", f"Digestion {enz} (InSillyClo)"
    if low == "pcr":
        return "pcr", "Amplification PCR globale (InSillyClo)"
    return "other", stem


def list_result_gels(sim: Simulation) -> dict:
    """Recense les gels pré-générés par InSillyClo dans le ZIP de résultats."""
    empty = {"global": [], "per_plasmid": {}, "has_any": False}
    if not sim.result:
        return empty

    by_stem: dict[str, dict[str, str]] = {}
    try:
        with sim.result.open("rb") as fh:
            if not zipfile.is_zipfile(fh):
                return empty
            fh.seek(0)
            with zipfile.ZipFile(fh, "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    name = Path(info.filename).name
                    if not _is_gel_image_name(name):
                        continue
                    stem = Path(name).stem
                    ext = Path(name).suffix.lower().lstrip(".")
                    by_stem.setdefault(stem, {})[ext] = name
    except (OSError, zipfile.BadZipFile, ValueError):
        return empty

    global_gels: list[dict] = []
    per_plasmid: dict[str, list[dict]] = {}

    for stem, exts in sorted(by_stem.items()):
        primary = exts.get("svg") or exts.get("png")
        if not primary:
            continue
        low = stem.lower()
        if low == "digestion" or low.startswith("digestion-") or low == "pcr":
            kind, label = _describe_global_gel(stem)
            global_gels.append({
                "stem": stem,
                "kind": kind,
                "label": label,
                "filename": primary,
                "svg": exts.get("svg"),
                "png": exts.get("png"),
            })
        elif "-digestion" in low:
            pid, rest = stem.split("-digestion", 1)
            enz = rest.lstrip("-")
            label = f"Digestion ({enz})" if enz else "Digestion"
            per_plasmid.setdefault(pid, []).append({
                "stem": stem,
                "kind": "digestion",
                "label": label,
                "filename": primary,
                "svg": exts.get("svg"),
                "png": exts.get("png"),
            })
        elif low.endswith("-pcr"):
            pid = stem[:-4]
            per_plasmid.setdefault(pid, []).append({
                "stem": stem,
                "kind": "pcr",
                "label": "PCR",
                "filename": primary,
                "svg": exts.get("svg"),
                "png": exts.get("png"),
            })

    kind_order = {"digestion": 0, "pcr": 1, "other": 2}
    global_gels.sort(
        key=lambda g: (kind_order.get(g["kind"], 9), g["stem"] != "digestion", g["stem"].lower())
    )

    return {
        "global": global_gels,
        "per_plasmid": per_plasmid,
        "has_any": bool(global_gels or per_plasmid),
    }


def read_result_gel_file(sim: Simulation, filename: str) -> tuple[bytes, str] | None:
    """Lit en toute sécurité un fichier image de gel (.svg ou .png) depuis le ZIP."""
    if not sim.result or not filename:
        return None
    if "/" in filename or "\\" in filename or ".." in filename or not _SAFE_NAME_RE.match(filename):
        return None
    ext = Path(filename).suffix.lower()
    if ext not in _GEL_EXTS:
        return None

    content_type = "image/svg+xml" if ext == ".svg" else "image/png"
    try:
        with sim.result.open("rb") as fh:
            if not zipfile.is_zipfile(fh):
                return None
            fh.seek(0)
            with zipfile.ZipFile(fh, "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    if Path(info.filename).name == filename:
                        return zf.read(info), content_type
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError):
        return None
    return None


def _parse_gb_length(raw_gb: str) -> int:
    """Extrait la longueur (en bp) d'un fichier GenBank, avec repli ORIGIN."""
    try:
        record = SeqIO.read(io.StringIO(raw_gb), "genbank")
        if len(record.seq) > 0:
            return len(record.seq)
    except Exception:
        pass
    m = _ORIGIN_RE.search(raw_gb)
    if not m:
        return 0
    return len(re.sub(r"[^A-Za-z]", "", m.group(1)))


def _load_plasmid_lengths(sim: Simulation) -> list[tuple[str, int]]:
    """Retourne la liste ordonnée (pID, longueur_bp) des plasmides `.gb` du ZIP."""
    if not sim.result:
        return []

    gb_entries: dict[str, bytes] = {}
    order: list[str] = []

    try:
        with sim.result.open("rb") as fh:
            if not zipfile.is_zipfile(fh):
                return []
            fh.seek(0)
            with zipfile.ZipFile(fh, "r") as zf:
                order = _read_db_order(zf)
                for info in zf.infolist():
                    if info.is_dir() or Path(info.filename).suffix.lower() != ".gb":
                        continue
                    pid = Path(info.filename).stem
                    gb_entries[pid] = zf.read(info)
    except (OSError, zipfile.BadZipFile, ValueError):
        return []

    if not gb_entries:
        return []

    ordered_pids = [pid for pid in order if pid in gb_entries]
    seen_pids = set(ordered_pids)
    ordered_pids.extend(sorted(pid for pid in gb_entries if pid not in seen_pids))

    lengths: list[tuple[str, int]] = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", BiopythonParserWarning)
        for pid in ordered_pids:
            raw_gb = gb_entries[pid].decode("utf-8", errors="replace")
            bp = _parse_gb_length(raw_gb)
            if bp > 0:
                lengths.append((pid, bp))
    return lengths


def count_result_plasmids(sim: Simulation) -> int:
    """Nombre de plasmides GenBank exploitables dans l'archive de résultats."""
    return len(_load_plasmid_lengths(sim))


def render_undigested_gel(sim: Simulation, *, fmt: str = "svg") -> tuple[bytes, str]:
    """Génère le gel ADN non digéré (tous les plasmides à leur longueur totale) via InSillyClo."""
    lengths = _load_plasmid_lengths(sim)
    if not lengths:
        raise GelError("Aucun plasmide GenBank exploitable dans les résultats.")

    out_fmt = "png" if fmt == "png" else "svg"
    content_type = "image/png" if out_fmt == "png" else "image/svg+xml; charset=utf-8"

    with tempfile.TemporaryDirectory(prefix="isc_gel_") as tmp:
        svg_path = Path(tmp) / "undigested.svg"
        png_path = Path(tmp) / "undigested.png"
        try:
            insillyclo.gel.produce_gel_image(
                filename=svg_path,
                plasmids=[(pid, [(bp, True)]) for pid, bp in lengths],
                text="Undigested plasmids by InSillyClo.",
            )
        except Exception as exc:
            raise GelError(f"Erreur InSillyClo lors du rendu du gel : {exc}") from exc

        target = png_path if out_fmt == "png" else svg_path
        if not target.exists():
            raise GelError("InSillyClo n'a produit aucun fichier de gel.")
        return target.read_bytes(), content_type
