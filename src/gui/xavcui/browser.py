"""Read-only clip inventory. Disk, XML and SIDB never substitute for one another."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import struct
import subprocess
from fractions import Fraction
from pathlib import Path
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .paths import (checked_rel, is_link, is_mxf_main, limited, occupied_clip_numbers,
                    real_root, tools, under, uri, volume_id)
from .snapshot import DB, ROOTS, capture

NS = "{http://xmlns.sony.net/pro/metadata/mediaprofile}"
VIDEO = {".mp4", ".mxf", ".mov", ".mts", ".m2ts", ".avi", ".mkv"}
PROF = bytes.fromhex("50524f4621d24fcebb88695cfac9c740")
MAX_XML = 16 * 1024**2
MAX_DB = 32 * 1024**2


def _token(root):
    watched = []
    for rel in (DB, *(r+"/MEDIAPRO.XML" for r in ROOTS)):
        try:
            s = under(root, rel).stat()
            watched.append((rel, s.st_ino, s.st_size, s.st_mtime_ns))
        except FileNotFoundError:
            pass
    return (str(root).casefold(), volume_id(root), tuple(watched))


def _manifest(path):
    data = limited(path, MAX_XML*4).decode("utf-8-sig")
    return csv.DictReader(io.StringIO(data, newline=""))


def _xml_assets(raw):
    root = ElementTree.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    if root.tag != NS+"MediaProfile":
        raise ValueError("Unrecognized MEDIAPRO namespace")
    contents = root.findall(NS+"Contents")
    if len(contents) != 1:
        raise ValueError("Expected one Contents element")
    system = root.find(f"{NS}Properties/{NS}System")
    return (root.get("version"), contents[0].findall(NS+"Material"),
            system.get("systemKind") if system is not None else None)


def _check_captured_assets(origin, base, captured):
    for name in ("CLIP", "SUB", "THMBNL", "TAKE"):
        prefix = base + "/" + name
        saved = {key: (int(row["size"]), int(row["last_write_time_ns"]))
                 for key, row in captured.items() if key.rpartition("/")[0] == prefix.casefold()}
        live = {}
        folder = under(origin, prefix)
        if folder.is_dir():
            for child in folder.iterdir():
                relative = child.relative_to(origin).as_posix()
                info = under(origin, relative).lstat()
                if child.is_file():
                    key = relative.casefold()
                    if key in live:
                        raise ValueError("Duplicate live asset path")
                    live[key] = info.st_size, info.st_mtime_ns
        if live != saved:
            raise ValueError(f"Live assets changed since capture: {prefix}")


def scan_card(root: str, *, backup_dir=None, _snapshot=None) -> dict:
    from .sidb import inspect_db
    origin = real_root(root)
    roots = [r for r in ROOTS if under(origin, r).is_dir()]
    snap_marker = under(origin, "_snapshot.json")
    # A file supplied by a card must never select snapshot mode or redirect I/O.
    fixture = (origin.parent != origin and volume_id(origin.parent) == volume_id(origin)
               and snap_marker.is_file() and _snapshot is None)
    started = _token(origin)
    snapshot, issues = None, []
    if _snapshot is not None:
        # Internal readback of a capture made by this invocation's caller;
        # verify its binding to the current mount before use.
        snapshot = real_root(_snapshot)
        if snapshot == origin or snapshot.is_relative_to(origin):
            raise ValueError("Invalid capture location")
    elif backup_dir is not None and not fixture and any(under(origin,r+"/CLIP").is_dir() for r in roots):
        snapshot = capture(origin, backup_dir)
    data_root = snapshot or origin
    captured, directories, evidence, snapshot_catalogs = {}, set(), {}, {}
    if fixture or snapshot:
        raw = limited(under(data_root, "_snapshot.json"), MAX_XML)
        evidence["_snapshot.json"] = hashlib.sha256(raw).hexdigest()
        info = json.loads(raw)
        if snapshot and os.path.normcase(os.path.abspath(info["card"])) != os.path.normcase(str(origin)):
            raise ValueError("Snapshot belongs to a different source")
        if snapshot and info.get("volume_id") != list(started[1]):
            raise ValueError("Snapshot has missing or different volume identity")
        issues.extend(map(str, info.get("errors", [])))
        for manifest in ("_metadata_manifest.csv", "_skipped_media_manifest.csv"):
            raw = limited(under(data_root,manifest),MAX_XML*4)
            evidence[manifest] = hashlib.sha256(raw).hexdigest()
            for item in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline="")):
                rel = checked_rel(item["relative_path"])
                if rel.casefold() in captured:
                    raise ValueError("Duplicate file in saved inventory")
                captured[rel.casefold()] = item
        raw = limited(under(data_root,"_dir_state.csv"),MAX_XML*4)
        evidence["_dir_state.csv"] = hashlib.sha256(raw).hexdigest()
        for item in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline="")):
            rel=checked_rel(item["relative_path"]).casefold()
            if rel in directories:
                raise ValueError("Duplicate directory in saved inventory")
            directories.add(rel)
        if fixture:
            roots = [r for r in ROOTS if r in roots or r.casefold() in directories
                     or any(name.startswith(r.casefold()+"/") for name in captured)]
        if snapshot:
            # Check absent layouts too, and parse only the bytes that passed the hash check.
            for rel, limit in ((DB, MAX_DB), *((r+"/MEDIAPRO.XML", MAX_XML) for r in ROOTS)):
                live, saved = under(origin, rel), under(snapshot, rel)
                expected = captured.get(rel.casefold(), {}).get("sha256")
                body = limited(live, limit) if live.is_file() else None
                if (hashlib.sha256(body).hexdigest() if body is not None else None) != expected:
                    raise ValueError("Catalog was removed, was added, or differs from the snapshot")
                saved_body = limited(saved, limit) if saved.is_file() else None
                if body != saved_body:
                    raise ValueError("Saved catalog does not match the verified live bytes")
                if saved_body is not None:
                    snapshot_catalogs[rel] = saved_body
    rows = {}

    def entry(rel):
        rel = checked_rel(rel)
        return rows.setdefault(rel.casefold(), dict(
            key=rel.casefold(), path=rel, name=rel.rsplit("/", 1)[-1], size=None, present=False,
            format="", fps="", audio="", db_mbps=None, thumbnail=None, issues=[], sources=[],
            captured=False, _thumbs=set(), _token=started, _stat=None, proxies=[]))

    has_database = DB in snapshot_catalogs if snapshot else under(data_root, DB).is_file()
    xml_count = 0
    model_hint = None
    xml_paths, db_paths = set(), set()
    xml_resources = set()
    orphans = []
    for base in roots:
        directory = under(origin, base+"/CLIP")
        if not directory.is_dir() and not (fixture and (base.casefold()+"/clip" in directories
                                                        or any(k.startswith(base.casefold()+"/clip/") for k in captured))):
            issues.append("Missing CLIP directory: "+base)
        if directory.is_dir():
            for child in directory.iterdir():
                if child.suffix.lower() not in VIDEO:
                    continue
                try:
                    rel = child.relative_to(origin).as_posix()
                    file = under(origin, rel)
                    if not file.is_file():
                        continue
                    s = file.stat()
                    row = entry(rel)
                    row.update(present=True,size=s.st_size,_stat=(s.st_ino,s.st_size,s.st_mtime_ns))
                    row["sources"].append("file")
                except (ValueError, OSError) as exc:
                    issues.append(str(exc))
        for rel, item in captured.items():
            if rel.startswith(base.casefold()+"/clip/") and rel.count("/") == base.count("/")+2 and Path(rel).suffix in VIDEO:
                row = entry(item["relative_path"])
                row["captured"] = True
                if fixture:
                    row["sources"].append("snapshot")
                if not row["present"]:
                    row["size"] = int(item["size"])
        xml_rel = base+"/MEDIAPRO.XML"
        if snapshot:
            if xml_rel not in snapshot_catalogs:
                continue
        else:
            xml = under(data_root, xml_rel)
            if not xml.is_file():
                continue
        xml_count += 1
        try:
            version, materials, model_hint = _xml_assets(
                snapshot_catalogs[xml_rel] if snapshot else limited(xml, MAX_XML))
            if version != "2.30":
                issues.append("Unsupported MEDIAPRO version: "+str(version))
            for node in materials:
                try:
                    rel = uri(node.get("uri",""))
                    if not rel.casefold().startswith("clip/") or rel.count("/")!=1 or Path(rel).suffix.lower() not in VIDEO:
                        raise ValueError("Material outside CLIP")
                    row = entry(base+"/"+rel)
                    if row["key"] in xml_paths:
                        row["issues"].append("Duplicate XML Material")
                        continue
                    xml_paths.add(row["key"])
                    row["sources"].append("XML")
                    row.update(format=node.get("videoType",""),fps=node.get("fps",""),audio=node.get("audioType",""))
                    for n in node:
                        if n.tag not in {NS+"RelevantInfo", NS+"Proxy"}:
                            continue
                        try:
                            asset = uri(n.get("uri",""))
                            xml_resources.add((base+"/"+asset).casefold())
                            if n.tag == NS+"Proxy":
                                if n.get("type") == "MP4" and _fits(asset, "sub", {".mp4"}):
                                    row["proxies"].append(base+"/"+asset)
                                continue
                            if n.get("type","").upper() in {"JPG","JPEG"}:
                                if not _fits(asset, "thmbnl", {".jpg",".jpeg"}):
                                    raise ValueError("Invalid thumbnail path")
                                row["_thumbs"].add(base+"/"+asset)
                            elif _fits(asset,"sub",VIDEO):
                                row["proxies"].append(base+"/"+asset)
                        except ValueError as exc:
                            row["issues"].append(f"Invalid RelevantInfo: {exc}")
                except (ValueError, OSError) as exc:
                    issues.append(f"Invalid Material: {exc}")
        except (ParseError, DefusedXmlException, ValueError, OSError) as exc:
            issues.append("MEDIAPRO: "+str(exc))
    if has_database:
        try:
            db = inspect_db(snapshot_catalogs[DB] if snapshot else limited(under(data_root, DB), MAX_DB))
            issues.extend(db["issues"])
            for movie in (*db["movies"], *db.get("unresolved",())):
                original = movie.get("paths") or [None]*4
                rel = original[0]
                base = next((r for r in roots if rel and _fits(rel,r+"/clip",VIDEO)),None)
                if not base:
                    orphans.append(movie)
                    issues.append("Unresolved database movie "+str(movie["number"]))
                    # Do not associate a guessed C-number with an unrelated physical file.
                    row = entry("unresolved/record-"+str(movie.get("index",len(orphans)))+"-C%04d"%movie["number"])
                else:
                    row = entry(rel)
                if row["key"] in db_paths:
                    row["issues"].append("Duplicate DB movie")
                    row["db_mbps"] = None
                    row["_thumbs"].clear()
                    continue
                db_paths.add(row["key"])
                row["sources"].append("DB")
                row["issues"].extend(movie.get("issues",[]))
                row["db_mbps"] = movie.get("db_mbps") if base else None
                thumb = movie.get("thumbnail")
                if base and thumb and not movie.get("issues") and _fits(thumb,base+"/thmbnl",{".jpg",".jpeg"}):
                    row["_thumbs"].add(checked_rel(thumb))
                if base and len(original)>=4 and original[3] and not movie.get("issues") and _fits(original[3],base+"/sub",VIDEO):
                    row["proxies"].append(original[3])
        except (ValueError, OSError) as exc:
            issues.append("DATABASE: "+str(exc))
    inventory_only = []
    for row in rows.values():
        key = row["key"]
        row["inventory_only"] = False
        if (any(is_mxf_main(row["path"], base) for base in roots)
                and key not in xml_paths and key not in db_paths and key not in xml_resources
                and not row["issues"] and row["sources"].count("file") <= 1):
            disk_only = row["present"] if not fixture else row["captured"]
            if snapshot:
                observed = row["_stat"]
                captured_row = captured.get(key)
                disk_only = bool(observed and captured_row and
                                 observed[1:] == (int(captured_row["size"]),
                                                  int(captured_row["last_write_time_ns"])))
            if disk_only:
                inventory_only.append(row["path"])
                row["inventory_only"] = True
        for flag, message in ((row["present"] or (fixture and row["captured"]), "Media file absent"),
                              (row["key"] in xml_paths, "No XML Material"), (row["key"] in db_paths,"No DB record")):
            if not flag:
                row["issues"].append(message)
        th = {s.casefold():s for s in row.pop("_thumbs")}
        if len(th)==1:
            row["thumbnail"] = next(iter(th.values()))
        elif th:
            row["issues"].append("Conflicting thumbnail references")
        if row["thumbnail"]:
            thumb_path = row["thumbnail"]
            try:
                if not under(origin,thumb_path).is_file() and not (fixture and thumb_path.casefold() in captured):
                    row["issues"].append("Referenced thumbnail absent")
            except (OSError,ValueError):
                row["issues"].append("Unsafe thumbnail")
                row["thumbnail"] = None
    related = {s.casefold() for row in rows.values() for s in row["proxies"]}
    for base in roots:
        proxies = {item["relative_path"] for rel,item in captured.items() if _fits(rel,base+"/sub",VIDEO)}
        sub = under(origin,base+"/SUB")
        if sub.is_dir():
            for path in sub.iterdir():
                try:
                    if path.suffix.casefold() in VIDEO and not is_link(path) and path.is_file():
                        proxies.add(path.relative_to(origin).as_posix())
                except OSError as exc:
                    issues.append(str(exc))
        issues.extend("Unassigned proxy: "+path for path in sorted(proxies) if path.casefold() not in related)
    if snapshot and roots == ["M4ROOT"]:
        _check_captured_assets(origin, "M4ROOT", captured)
    if started != _token(origin):
        raise ValueError("Card changed during scan")
    catalog_rows = [row for row in rows.values() if not row["inventory_only"]]
    state = ("conflicting_layouts" if len(roots)>1 else
             "uninitialized" if not xml_count and not has_database and not rows else
             "partial" if not has_database or not xml_count or not roots else
             "inconsistent" if issues or any(row["issues"] for row in catalog_rows) else
             "healthy" if catalog_rows else "healthy_empty")
    occupied = occupied_clip_numbers(occupied_paths(origin, roots, captured, directories, rows), roots)
    occupied.update(r["number"] for r in orphans)
    return dict(layout=" + ".join(roots) or "unknown", state=state, issues=issues, occupied=sorted(occupied),
                catalog_system_kind=model_hint, snapshot_evidence=evidence,
                inventory_only=sorted(inventory_only),
                snapshot=str(snapshot or origin) if fixture or snapshot else None,
                rows=sorted(rows.values(), key=lambda r:r["key"]), writable=False,
                saved_capture=fixture)


def _fits(path, directory, extensions):
    parent, _, name = path.rpartition("/")
    return parent.casefold()==directory.casefold() and Path(name).suffix.casefold() in extensions


def occupied_paths(origin, roots, captured, directories, rows):
    yield from captured
    yield from directories
    yield from (r["path"] for r in rows.values())
    for root in roots:
        for name in ("CLIP","SUB","THMBNL","TAKE"):
            folder=under(origin,root+"/"+name)
            if folder.is_dir():
                yield from (p.relative_to(origin).as_posix() for p in folder.iterdir())


def _asset(root, row, *, thumbnail=False):
    origin = real_root(root)
    if row.get("_token") != _token(origin):
        raise ValueError("Selection changed; refresh the card")
    rel = checked_rel(row["thumbnail" if thumbnail else "path"])
    main = checked_rel(row["path"])
    base = next((r for r in ROOTS if _fits(main,r+"/clip",VIDEO)), None)
    if not base or not _fits(rel,base+("/thmbnl" if thumbnail else "/clip"),{".jpg",".jpeg"} if thumbnail else VIDEO):
        raise ValueError("Not a clip resource")
    path = under(origin, rel)
    if not path.is_file():
        raise FileNotFoundError(rel)
    if not thumbnail:
        s = path.stat()
        if row.get("_stat") != (s.st_ino,s.st_size,s.st_mtime_ns):
            raise ValueError("Media changed after scan")
    return path


def _header_bitrate(path):
    if path.suffix.casefold() != ".mp4":
        return None
    size = path.stat().st_size
    with path.open("rb") as f:
        for _ in range(256):
            start = f.tell()
            head = f.read(8)
            if len(head) != 8:
                return None
            length, typ = struct.unpack(">I4s",head)
            h = 8
            if length == 1:
                raw = f.read(8)
                if len(raw)!=8:
                    return None
                length, h = int.from_bytes(raw,"big"),16
            if not length:
                length = size-start
            if length<h or start+length>size:
                return None
            if typ == b"uuid" and 24 <= length-h <= 65536:
                buf = f.read(length-h)
                if buf[:16]==PROF:
                    j=24
                    while j+8<=len(buf):
                        n,tag=struct.unpack_from(">I4s",buf,j)
                        if n<8 or j+n>len(buf):
                            return None
                        if tag==b"VPRF" and n==52:
                            a=buf[j+8:j+n]
                            if a[:8]!=bytes.fromhex("0000000000000001") or a[8:12] not in {b"avc1",b"hvc1",b"hev1"}:
                                return None
                            avg,peak,rate1,rate2,w,hgt=struct.unpack_from(">4I2H",a,20)
                            if 0<avg<=peak<=2_000_000 and w>0 and hgt>0 and rate1 and rate2:
                                return avg
                            return None
                        j+=n
            f.seek(start+length)
    return None


def inspect_clip(root, row):
    path = _asset(root,row)
    if path.suffix.casefold() == ".mxf":
        return dict(format="MXF", dimensions=None, actual_bps=None, header_kbps=None)
    ffprobe = tools()[1]
    fields = ("stream=codec_type,codec_name,profile,pix_fmt,width,height,avg_frame_rate,"
              "bit_rate,channels,sample_rate:stream_disposition=attached_pic")
    result = subprocess.run([str(ffprobe),"-v","error","-protocol_whitelist","file",
                             "-format_whitelist","mov,mpegts,avi,matroska,asf","-show_entries",fields,
                             "-of","json",str(path)],capture_output=True,timeout=15,check=True,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    streams=json.loads(result.stdout)["streams"]
    v=next((s for s in streams if s.get("codec_type")=="video" and not s.get("disposition",{}).get("attached_pic")), {})
    fps=v.get("avg_frame_rate","")
    try:
        display_fps=f"{float(Fraction(fps)):.3f}".rstrip("0").rstrip(".")
    except (ValueError,ZeroDivisionError):
        display_fps=""
    result = dict(format=" ".join(filter(None,(v.get("codec_name"),v.get("profile"),v.get("pix_fmt")))),
                  dimensions=f"{v['width']} × {v['height']}" if v.get("width") and v.get("height") else "",
                  fps=display_fps, actual_bps=int(v["bit_rate"]) if str(v.get("bit_rate","")).isdigit() else None,
                  header_kbps=_header_bitrate(path), audio="; ".join(
                      f"{s.get('codec_name','?')} · {s.get('channels','?')} ch · {s.get('sample_rate','?')} Hz"
                      for s in streams if s.get("codec_type")=="audio"))
    _asset(root,row)
    return result


def thumbnail_bytes(root,row):
    if not row.get("thumbnail"):
        return None
    from PIL import Image
    try:
        path = _asset(root,row,thumbnail=True)
    except FileNotFoundError:
        return None
    raw = limited(path,4*1024**2)
    with Image.open(io.BytesIO(raw),formats=("JPEG",)) as im:
        if im.width>4096 or im.height>4096 or im.width*im.height>8_000_000:
            raise ValueError("Oversize thumbnail")
        im.draft("RGB",(256,192))
        im.thumbnail((256,192))
        out=io.BytesIO()
        im.convert("RGB").save(out,"JPEG",quality=88)
    return out.getvalue()


def reveal_clip(root,row):
    import pythoncom
    from win32com.shell import shell
    path=_asset(root,row)
    pythoncom.CoInitialize()
    try:
        pidl=shell.SHParseDisplayName(str(path),0)[0]
        shell.SHOpenFolderAndSelectItems(pidl[:-1], [pidl[-1:]], 0)
    finally:
        pythoncom.CoUninitialize()
