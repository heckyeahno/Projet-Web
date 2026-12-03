import csv
import inspect
import io
import logging
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from django.core.files.base import ContentFile

from plasmids.models import Collection, MappingEntry, MappingTable, Plasmid

from .models import Simulation

log = logging.getLogger(__name__)

SEQ_EXTS = {".gb", ".gbk", ".genbank", ".fa", ".fasta", ".fna", ".dna"}


class SimulationError(Exception):
    pass


def is_seq_file(fname: str) -> bool:
    name = Path(fname).name
    if not name or name.startswith(".") or "__MACOSX" in Path(fname).parts:
        return False
    return Path(name).suffix.lower() in SEQ_EXTS


def _uniq_dst(d: Path, fname: str) -> Path:
    cand = d / fname
    if not cand.exists():
        return cand
    stem, suf = Path(fname).stem, Path(fname).suffix
    i = 1
    while True:
        cand = d / f"{stem}_{i}{suf}"
        if not cand.exists():
            return cand
        i += 1


def _parse_seq_bytes(fname: str, raw: bytes) -> tuple[str, str, str, str]:
    txt = raw.decode("utf-8", errors="ignore")
    stem = Path(fname).stem
    suf = Path(fname).suffix.lower()
    if suf in {".gb", ".gbk", ".genbank"}:
        pid = stem[:50]
        m_org = re.search(r"ORIGIN\s*(.*?)//", txt, re.S)
        seq = re.sub(r"[^A-Za-z]", "", m_org.group(1)).upper() if m_org else ""
        return pid, stem[:100], seq, txt
    if suf in {".fa", ".fasta", ".fna"}:
        lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
        hdr = lines[0][1:].split()[0] if lines and lines[0].startswith(">") else stem
        seq = "".join(ln for ln in lines if not ln.startswith(">")).upper()
        return hdr[:50], stem[:100], seq, ""
    return stem[:50], stem[:100], "", txt


def import_col_from_arch(f, name: str, owner) -> Collection:
    col = Collection.objects.create(name=name[:200], owner=owner, is_public=False)
    items: list[tuple[str, bytes]] = []
    f.seek(0)
    if zipfile.is_zipfile(f):
        f.seek(0)
        with zipfile.ZipFile(f, "r") as zf:
            for m in zf.infolist():
                if m.is_dir():
                    continue
                mp = Path(m.filename)
                if mp.is_absolute() or ".." in mp.parts or not is_seq_file(m.filename):
                    continue
                items.append((mp.name, zf.read(m)))
    else:
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r:*") as tf:
            for m in tf.getmembers():
                if not m.isfile():
                    continue
                mp = Path(m.name)
                if mp.is_absolute() or ".." in mp.parts or not is_seq_file(m.name):
                    continue
                fo = tf.extractfile(m)
                if fo is not None:
                    items.append((mp.name, fo.read()))
    f.seek(0)

    col.n_dup = 0
    for fname, raw in items:
        pid, pname, seq, gb = _parse_seq_bytes(fname, raw)
        plasmid = Plasmid.objects.filter(sequence=seq).first() if seq else None
        if plasmid is None:
            plasmid = Plasmid.objects.create(
                pid=pid, name=pname, sequence=seq, length=len(seq), genbank=gb
            )
        else:
            col.n_dup += 1
        col.plasmids.add(plasmid)
    return col


def import_map_from_file(f, name: str, owner) -> MappingTable:
    mt = MappingTable.objects.create(name=name[:200], owner=owner, is_public=False)
    f.seek(0)
    txt = f.read().decode("utf-8-sig", errors="ignore")
    f.seek(0)
    if not txt.strip():
        return mt

    sample = txt[:2048]
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        delim = ";" if ";" in sample and "," not in sample else ","

    rows = [
        [c.strip() for c in r]
        for r in csv.reader(io.StringIO(txt), delimiter=delim)
        if any(c.strip() for c in r)
    ]
    if not rows:
        return mt

    hdr = [c.lower() for c in rows[0]]
    id_i, name_i, type_i = None, None, None
    for i, h in enumerate(hdr):
        if h in {"id", "pid", "plasmid_id", "input_part_id", "identifiant"}:
            id_i = i
        elif h in {"name", "nom", "part_name", "plasmid_name"}:
            name_i = i
        elif h in {"type", "part_type"}:
            type_i = i

    if id_i is not None and name_i is not None:
        data_rows = rows[1:]
    else:
        name_i, id_i = 0, 1
        type_i = 2 if len(rows[0]) > 2 else None
        data_rows = rows

    seen: set[str] = set()
    entries = []
    for r in data_rows:
        if len(r) <= max(id_i, name_i):
            continue
        pid = r[id_i][:50]
        pname = r[name_i][:100]
        ptype = r[type_i][:50] if (type_i is not None and len(r) > type_i) else ""
        if not pid or pid in seen:
            continue
        seen.add(pid)
        entries.append(MappingEntry(table=mt, pid=pid, name=pname, type=ptype))

    if entries:
        MappingEntry.objects.bulk_create(entries)
    return mt


def _export_cols(cols: list[Collection], dst: Path) -> list[Path]:
    dst.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    for col in cols:
        for p in col.plasmids.all():
            safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", p.pid) or f"plasmid_{p.pk}"
            if p.genbank.strip():
                fp = _uniq_dst(dst, f"{safe_id}.gb")
                fp.write_text(p.genbank, encoding="utf-8")
            else:
                fp = _uniq_dst(dst, f"{safe_id}.fasta")
                fp.write_text(f">{p.pid}\n{p.sequence}\n", encoding="utf-8")
            out.append(fp)
    return out


def _export_maps(maps: list[MappingTable], dst: Path) -> list[Path]:
    dst.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    for i, mt in enumerate(maps):
        entries = list(mt.entries.all())
        if not entries:
            continue
        fp = dst / f"map_{i}_{mt.pk}.csv"
        has_type = any(e.type for e in entries)
        with open(fp, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            if has_type:
                w.writerow(["pID", "Name", "Type"])
                for e in entries:
                    w.writerow([e.pid, e.name, e.type])
            else:
                w.writerow(["pID", "Name"])
                for e in entries:
                    w.writerow([e.pid, e.name])
        out.append(fp)
    return out


def _cp_field_f(ff, dst_dir: Path, pfx: str = "") -> Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    name = Path(ff.name).name
    tgt = _uniq_dst(dst_dir, f"{pfx}{name}" if pfx else name)
    with ff.open("rb") as src, open(tgt, "wb") as dst:
        shutil.copyfileobj(src, dst)
    return tgt


def _parse_conc_csv(p: Path) -> dict[str, float]:
    res: dict[str, float] = {}
    txt = p.read_text(encoding="utf-8-sig")
    if not txt.strip():
        return res

    sample = txt[:2048]
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        delim = ";" if ";" in sample and "," not in sample else ","

    for i, row in enumerate(csv.reader(io.StringIO(txt), delimiter=delim)):
        cells = [c.strip() for c in row]
        if len(cells) < 2 or all(not c for c in cells):
            continue
        k, raw = cells[0], cells[1]
        try:
            v = float(raw.replace(",", "."))
        except ValueError:
            if i == 0:
                continue
            raise SimulationError(f"Concentration invalide pour '{k}' : '{raw}'.")
        if v <= 0:
            raise SimulationError(f"La concentration pour '{k}' doit être > 0.")
        res[k] = v
    return res


def build_conc_f(sim: Simulation, wd: Path) -> Path | None:
    merged: dict[str, float] = {}

    if sim.conc_f:
        up = _cp_field_f(sim.conc_f, wd / "in", pfx="conc_")
        if up.suffix.lower() not in {".csv", ".tsv", ".txt"}:
            if not sim.plasmid_C:
                return up
        else:
            merged.update(_parse_conc_csv(up))

    if sim.plasmid_C:
        for k, raw in sim.plasmid_C.items():
            try:
                v = float(raw)
            except (TypeError, ValueError) as exc:
                raise SimulationError(f"Concentration invalide pour '{k}' : {raw}") from exc
            if v <= 0:
                raise SimulationError(f"La concentration pour '{k}' doit être > 0.")
            merged[str(k).strip()] = v

    if not merged:
        return None

    out = wd / "in" / "concentrations.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["plasmid_id", "concentration"])
        for k, v in merged.items():
            w.writerow([k, v])
    return out


def build_cli_cmd(
    *,
    exe: list[str],
    tpl_p: Path,
    map_fs: list[Path],
    p_dir: Path,
    out_dir: Path,
    enzs: list[str],
    pairs: list[tuple[str, str]],
    prim_f: Path | None,
    conc_p: Path | None,
    dil: dict[str, float],
) -> list[str]:
    cmd = [
        *exe,
        "simulate",
        "--input-template-filled",
        str(tpl_p),
        "--plasmid-repository",
        str(p_dir),
        "-o",
        str(out_dir),
    ]

    for mf in map_fs:
        cmd.extend(["--input-parts-file", str(mf)])
    for e in enzs:
        cmd.extend(["--restriction-enzyme-gel", e])
    for fwd, rev in pairs:
        cmd.extend(["--primer-pair", f"{fwd},{rev}"])
    if prim_f is not None:
        cmd.extend(["--primers-file", str(prim_f)])
    if conc_p is not None:
        cmd.extend(["--concentration-file", str(conc_p)])

    flags = {
        "default_mass_concentration": "--default-mass-concentration",
        "expected_concentration_in_output": "--expected-concentration-in-output",
        "output_plasmid_expected_volume": "--output-plasmid-expected-volume",
        "enzyme_and_buffer_volume": "--enzyme-and-buffer-volume",
        "minimal_puncture_volume": "--minimal-puncture-volume",
        "puncture_volume_10x": "--puncture-volume-10x",
        "minimal_remaining_well_volume": "--minimal-remaining-well-volume",
    }
    for k, v in dil.items():
        if v is None:
            continue
        cmd.extend([flags.get(k, f"--{k.replace('_', '-')}"), str(v)])

    return cmd


def _try_py_api(
    *,
    tpl_p: Path,
    map_fs: list[Path],
    p_dir: Path,
    out_dir: Path,
    enzs: list[str],
    pairs: list[tuple[str, str]],
    prim_f: Path | None,
    conc_p: Path | None,
    dil: dict[str, float],
) -> bool:
    try:
        import insillyclo.data_source
        import insillyclo.observer
        import insillyclo.simulator
    except ImportError:
        return False

    kwargs = {
        "observer": insillyclo.observer.InSillyCloCliObserver(
            debug=True, fail_on_error=True
        ),
        "settings": None,
        "data_source": insillyclo.data_source.DataSourceHardCodedImplementation(),
        "input_template_filled": tpl_p,
        "input_parts_files": map_fs,
        "gb_plasmids": sorted(p_dir.glob("*.gb")),
        "output_dir": out_dir,
        "enzyme_names": enzs or [],
        "sbol_export": False,
    }
    if prim_f is not None:
        kwargs["primers_file"] = prim_f
        kwargs["primer_id_pairs"] = pairs
    if conc_p is not None:
        kwargs["concentration_file"] = conc_p
    if dil.get("default_mass_concentration"):
        kwargs["default_mass_concentration"] = dil["default_mass_concentration"]

    try:
        insillyclo.simulator.compute_all(**kwargs)
    except TypeError:
        return False
    except Exception as exc:
        log.exception("Échec de compute_all")
        raise SimulationError(
            f"Erreur InSillyClo (API Python) : {type(exc).__name__}: {exc}"
        ) from exc

    return True


def _run_cli(**kw) -> None:
    bin_p = shutil.which("insillyclo")
    exe = [bin_p] if bin_p else [sys.executable, "-m", "insillyclo"]
    cmd = build_cli_cmd(exe=exe, **kw)
    log.info("Lancement InSillyClo : %s", " ".join(cmd))

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise SimulationError("Moteur InSillyClo introuvable.") from exc

    if res.returncode != 0:
        det = (res.stderr or res.stdout or "").strip()
        if "No module named insillyclo" in det:
            raise SimulationError("Le package 'insillyclo' n'est pas installé.")
        raise SimulationError(
            f"Échec InSillyClo (code {res.returncode})" + (f" : {det}" if det else ".")
        )


def _exec_isc(**kw) -> None:
    if not _try_py_api(**kw):
        _run_cli(**kw)


def _zip_dir(d: Path) -> bytes:
    buf = io.BytesIO()
    fs = sorted(p for p in d.rglob("*") if p.is_file())
    if not fs:
        raise SimulationError("Aucun fichier de résultat produit par la simulation.")
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in fs:
            zf.write(f, arcname=f.relative_to(d).as_posix())
    return buf.getvalue()

def build_produced_plasmids_zip(sim: Simulation) -> bytes:
    """Construit un fichier zip contenant tous les plasmides produits par la simulation."""
    if not sim.result:
        raise SimulationError("Aucun résultat disponible.")
    buf = io.BytesIO()
    n = 0
    with sim.result.open("rb") as fh, zipfile.ZipFile(fh, "r") as src:
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                if info.is_dir() or Path(info.filename).suffix.lower() != ".gb":
                    continue
                dst.writestr(Path(info.filename).name, src.read(info))
                n += 1
    if n == 0:
        raise SimulationError("Aucun plasmide produit dans les résultats.")
    return buf.getvalue()

def list_res_files(sim: Simulation) -> list[str]:
    if not sim.result:
        return []
    try:
        with sim.result.open("rb") as fh:
            if not zipfile.is_zipfile(fh):
                return [Path(sim.result.name).name]
            fh.seek(0)
            with zipfile.ZipFile(fh, "r") as zf:
                return sorted(i.filename for i in zf.infolist() if not i.is_dir())
    except (OSError, zipfile.BadZipFile):
        return []


# --- Analyse des resultats ------------------------------------------------
# Je lis le zip de resultats pour montrer ce qui s'est passe, sans telecharger.
# Si un fichier manque ou est bizarre, je saute cette partie la.
# En cas de souci je renvoie None : la page doit rester affichable.

def _read_text(zf: zipfile.ZipFile, name: str) -> str | None:
    """Lit un fichier texte du zip par son nom de base, avec BOM et fallback."""
    for info in zf.infolist():
        if info.is_dir() or Path(info.filename).name.lower() != name.lower():
            continue
        try:
            raw = zf.read(info)
        except (OSError, KeyError, RuntimeError):
            return None
        return raw.decode("utf-8-sig", errors="replace")
    return None


def _parse_db_csv(txt: str | None) -> list[dict]:
    """DB_produced_plasmid.csv : pID;Name;Type (separateur ';' )."""
    if not txt:
        return []
    out = []
    try:
        reader = csv.DictReader(io.StringIO(txt), delimiter=";")
        if not reader.fieldnames:
            return []
        fields = {f.strip().lower(): f for f in reader.fieldnames}
        def col(key):
            return fields.get(key)
        pid_c, name_c, type_c = col("pid"), col("name"), col("type")
        for row in reader:
            if not pid_c:
                break
            pid = (row.get(pid_c) or "").strip()
            if not pid:
                continue
            out.append({
                "pid": pid,
                "name": (row.get(name_c) or "").strip() if name_c else "",
                "type": (row.get(type_c) or "").strip() if type_c else "",
            })
    except (csv.Error, ValueError, TypeError):
        return []
    return out


def _parse_combinations(txt: str | None) -> dict[str, list[str]]:
    """auto-gg-combination-to-make.csv : '<pID> <name>,piece1,piece2,...'."""
    result: dict[str, list[str]] = {}
    if not txt:
        return result
    try:
        for line in io.StringIO(txt):
            line = line.strip()
            if not line:
                continue
            cells = [c.strip() for c in line.split(",")]
            head = cells[0].split(None, 1)
            pid = head[0] if head else ""
            if not pid:
                continue
            result[pid] = [c for c in cells[1:] if c]
    except (ValueError, TypeError):
        pass
    return result


def _parse_gb_lengths(zf: zipfile.ZipFile) -> dict[str, int]:
    """Lit la taille en bp depuis la ligne LOCUS des fichiers .gb."""
    lengths: dict[str, int] = {}
    rgx = re.compile(r"^LOCUS\s+\S+\s+(\d+)\s+bp", re.IGNORECASE)
    for info in zf.infolist():
        if info.is_dir() or Path(info.filename).suffix.lower() != ".gb":
            continue
        try:
            txt = zf.read(info).decode("utf-8", errors="replace")
        except (OSError, KeyError, RuntimeError):
            continue
        for line in txt.splitlines()[:10]:
            m = rgx.match(line)
            if m:
                lengths[Path(info.filename).name] = int(m.group(1))
                break
    return lengths


def analyze_result(sim: Simulation) -> dict | None:
    """Resume lisible du zip de resultats, ou None si rien a afficher."""
    if not sim.result:
        return None
    try:
        with sim.result.open("rb") as fh:
            if not zipfile.is_zipfile(fh):
                return None
            fh.seek(0)
            with zipfile.ZipFile(fh, "r") as zf:
                db = _parse_db_csv(_read_text(zf, "DB_produced_plasmid.csv"))
                combos = _parse_combinations(
                    _read_text(zf, "auto-gg-combination-to-make.csv")
                )
                lengths = _parse_gb_lengths(zf)
    except (OSError, zipfile.BadZipFile, ValueError):
        return None

    if not db and not combos:
        return None

    if not db:
        db = [{"pid": pid, "name": "", "type": ""} for pid in combos]

    types: dict[str, int] = {}
    parts: dict[str, int] = {}
    per_plasmid: dict[int, int] = {}
    rows = []
    for p in db:
        pid = p["pid"]
        t = p["type"] or "?"
        types[t] = types.get(t, 0) + 1
        pieces = combos.get(pid, [])
        per_plasmid[len(pieces)] = per_plasmid.get(len(pieces), 0) + 1
        for piece in set(pieces):
            parts[piece] = parts.get(piece, 0) + 1
        gb_name = next((n for n in lengths if Path(n).stem == pid), None)
        rows.append({**p, "parts": len(pieces), "length": lengths.get(gb_name) if gb_name else None})

    all_lengths = [v for v in lengths.values() if v > 0]
    length_stats = None
    if all_lengths:
        length_stats = {
            "min": min(all_lengths),
            "max": max(all_lengths),
            "avg": round(sum(all_lengths) / len(all_lengths)),
        }

    return {
        "count": len(db),
        "types": sorted(types.items(), key=lambda kv: (-kv[1], kv[0])),
        "parts_total": len(parts),
        "parts_top": sorted(parts.items(), key=lambda kv: (-kv[1], kv[0]))[:5],
        "parts_per_plasmid": sorted(per_plasmid.items()),
        "lengths": length_stats,
        "plasmids": rows,
    }


def run_sim(sim: Simulation) -> Simulation:
    if not sim.filled_template:
        raise SimulationError("Le template de campagne rempli est manquant.")

    cols = list(sim.collections.prefetch_related("plasmids"))
    if not cols:
        raise SimulationError("Au moins une collection de plasmides est requise.")

    maps = list(sim.mapping_tables.prefetch_related("entries"))
    if not maps:
        raise SimulationError("Au moins une table de correspondance est requise.")

    sim.status = Simulation.Status.RUNNING
    sim.err_msg = ""
    sim.save(update_fields=["status", "err_msg"])

    try:
        with tempfile.TemporaryDirectory(prefix=f"isc_sim_{sim.pk}_") as tmp:
            wd = Path(tmp)
            in_dir = wd / "in"
            p_dir = wd / "plasmids"
            m_dir = wd / "maps"
            out_dir = wd / "out"
            out_dir.mkdir(parents=True, exist_ok=True)

            tpl_p = _cp_field_f(sim.filled_template, in_dir, pfx="tpl_")
            seqs = _export_cols(cols, p_dir)
            if not seqs:
                raise SimulationError(
                    "Aucune séquence de plasmide trouvée dans les collections sélectionnées."
                )

            map_fs = _export_maps(maps, m_dir)
            if not map_fs:
                raise SimulationError("Aucune correspondance trouvée dans les tables sélectionnées.")

            prim_f = _cp_field_f(sim.primers_f, in_dir, pfx="prim_") if sim.primers_f else None
            conc_p = build_conc_f(sim, wd)

            _exec_isc(
                tpl_p=tpl_p,
                map_fs=map_fs,
                p_dir=p_dir,
                out_dir=out_dir,
                enzs=sim.get_enzymes(),
                pairs=sim.get_primers(),
                prim_f=prim_f,
                conc_p=conc_p,
                dil=sim.get_dil_kwargs(),
            )

            zbytes = _zip_dir(out_dir)
            sim.result.save(f"simulation_{sim.pk}_results.zip", ContentFile(zbytes), save=False)
            sim.status = Simulation.Status.SUCCESS
            sim.err_msg = ""
            sim.save(update_fields=["result", "status", "err_msg"])
            return sim

    except SimulationError as exc:
        sim.status = Simulation.Status.FAILED
        sim.err_msg = str(exc)
        sim.save(update_fields=["status", "err_msg"])
        raise
    except Exception as exc:
        log.exception("Erreur interne simulation %s", sim.pk)
        sim.status = Simulation.Status.FAILED
        sim.err_msg = f"Erreur interne : {exc}"
        sim.save(update_fields=["status", "err_msg"])
        raise SimulationError(sim.err_msg) from exc
