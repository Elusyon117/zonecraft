r"""Which mods conflict: the installed ones in ~mods, your own (their release candidates or test paks), and any folder
of paks you are putting together as a collection.

    py -I conflicts.py scan [--mods DIR] [--yours MODROOT ...] [--collection DIR ...] [--only-yours] [--json]
    py -I conflicts.py scan --listing FILE.json ...      (test: containers' file lists from a JSON file, no kit needed)

How it decides (knowledge/compatibility.md, config-files.md):
- **Assets**: one mod's copy of a package wins outright, nothing merges. The higher mount order wins (`_P` 103, `_<N>_P`
  3 + 100 * (N + 1), kit names 3). At the same order the path inside ~mods decides, without case, folders included
  (seen in the game's logs and in game): in a `.pak` the name that sorts last wins, in a `.utoc` container the one that
  sorts first. Same hash in both = the same file, harmless.
- **The same cfg path in two mods** (GameData, DLCGameData, ModGameData): one copy replaces the other whole, as above.
- **Cfg patches** (`X.cfg_patch_<Mod>`, any `.cfg` in a `<X>Prototypes/` folder): mods patching the same file
  coexist unless they touch the same field. Every pair of patch files is compared field by field: a struct without
  {bpatch} replaces its whole node, so it overlaps every field under it. The game reads patches in the order of the
  cfg's own path, without case, whatever the paks are called: the later one wins the field. How files in different
  folders of one table are ordered is only partly known; where the two possible orders disagree the verdict is `tie`.
New content (/<Mod>/ packages, a mod's own ModGameData folder) does not conflict.

Containers are listed with the kit's `UnrealPak.exe <file> -List`; the lists are cached by size and date in
%LOCALAPPDATA%\zonecraft\conflicts\lists.json, so a second scan is quick. Prints one JSON object with --json:
    {atMs, sources, mods: [{name, files, order, isYours, source}], conflicts: [{kind, what, mods: [{name, file,
     order}] (winner first), verdict same|wins|tie|risky, note, isYours}], errors}
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "data"))
from hconf import CFG, KIT, MODS_DIR  # noqa: E402
import cfg_parse  # noqa: E402

CONTAINERS = (".pak", ".utoc")
GAMEDATA = "gamelite/gamedata/"
OTHER_DATA = ("gamelite/dlcgamedata/", "gamelite/modgamedata/")  # their targets keep the folder name in front
# Assets many mods override; a conflict on one of these is worth a closer look even when one side wins.
HOT = ("animbp_player", "bp_stalker2character", "imc_exploration", "da_inputelementsmodels", "w_gamehud",
       "corevariables.cfg")


def priority(fname):
    m = re.search(r"_(\d+)_P\.(pak|utoc|ucas)$", fname, re.I)
    if m:
        return 3 + 100 * (int(m.group(1)) + 1)
    return 103 if re.search(r"_P\.(pak|utoc|ucas)$", fname, re.I) else 3


def stem(fname):
    return re.sub(r"\.(pak|utoc|ucas|sig)$", "", fname, flags=re.I)


def mod_name_of(stem_):
    """A readable mod name from a container stem: zzzz_MyMod_P, MyModStalker2-Windows-OverrideContent_P -> MyMod."""
    s = re.sub(r"(_\d+)?_P$", "", stem_, flags=re.I)
    s = re.sub(r"Stalker2-Windows-(OverrideContent|NewContent)$", "", s, flags=re.I)
    s = re.sub(r"_?(OverrideContent|NewContent)$", "", s, flags=re.I)
    s = re.sub(r"^z+_", "", s, flags=re.I)
    return s.strip("_- ") or stem_


# ---------------------------------------------------------------- listing containers

LIST_LINE = re.compile(r'"(?P<path>[^"]+)"(?:.*?size:\s*(?P<size>\d+))?(?:.*?(?:sha1|hash):\s*(?P<sha>[0-9A-Fa-f]+))?')
MOUNT = re.compile(r'with mount point "([^"]*)"')
LISTS = "v2"  # raise when parse_listing changes: old cached lists are then read again


def parse_listing(text):
    """UnrealPak -List output -> {path: sha1 or ''} (paths from the game's folder on, forward slashes). A .pak is listed
    relative to its mount point, which the "Listing ..." line names; a .utoc with whole paths."""
    out, mount = {}, ""
    for line in text.splitlines():
        m = MOUNT.search(line)
        if m:
            mount = m.group(1).replace("\\", "/").rstrip("/") + "/"
            continue
        m = LIST_LINE.search(line)
        if not m:
            continue
        p = m.group("path").replace("\\", "/").lstrip("/")
        p = re.sub(r"^(\.\./)+", "", p if p.startswith("../") else mount + p).lstrip("/")
        if "." not in os.path.basename(p):
            continue
        out[p] = (m.group("sha") or "").upper()
    return out


def unrealpak():
    exe = os.path.join(KIT, "Engine", "Binaries", "Win64", "UnrealPak.exe") if KIT else ""
    return exe if exe and os.path.exists(exe) else ""


class Lister:
    def __init__(self, listing_file=None):
        self.fixed = None
        if listing_file:
            with open(listing_file, encoding="utf-8") as f:
                self.fixed = json.load(f)
        local = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        self.cache_path = os.path.join(local, "zonecraft", "conflicts", "lists.json")
        self.cache = {}
        if not self.fixed and os.path.exists(self.cache_path):
            try:
                with open(self.cache_path, encoding="utf-8") as f:
                    self.cache = json.load(f)
            except (OSError, ValueError):
                self.cache = {}
        self.dirty = False

    def files(self, path):
        """{inner path: sha1} for one container."""
        if self.fixed is not None:
            return self.fixed.get(os.path.basename(path), {})
        st = os.stat(path)
        key = f"{LISTS}|{os.path.abspath(path).lower()}|{st.st_size}|{int(st.st_mtime)}"
        if key in self.cache:
            return self.cache[key]
        exe = unrealpak()
        if not exe:
            raise RuntimeError("the Zone Kit is not set up (UnrealPak.exe lists the paks); run tools/setup/setup.ps1")
        r = subprocess.run([exe, path, "-List"], capture_output=True, text=True, errors="replace", timeout=600)
        files = parse_listing(r.stdout)
        if r.returncode != 0 and not files:
            raise RuntimeError(f"UnrealPak could not list {os.path.basename(path)}: {(r.stderr or r.stdout)[-200:]}")
        self.cache[key] = files
        self.dirty = True
        self.save()  # kept as it goes: a scan cut short does not list this pak again
        return files

    def extract(self, container, inner, out_dir):
        """One file out of a container; returns its local path or None."""
        if self.fixed is not None:
            text = self.fixed.get("__text__", {}).get(f"{os.path.basename(container)}:{inner}")
            if text is None:
                return None
            p = os.path.join(out_dir, re.sub(r"[^A-Za-z0-9_.-]", "_", inner))
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            return p
        exe = unrealpak()
        if not exe:
            return None
        sub = os.path.join(out_dir, re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.basename(container)))
        os.makedirs(sub, exist_ok=True)
        subprocess.run([exe, container, "-Extract", sub, f"-Filter=*{os.path.basename(inner)}"],
                       capture_output=True, text=True, errors="replace", timeout=600)
        best = None  # the file whose folders fit `inner` furthest up (the same name can be there twice)
        for dp, _, fs in os.walk(sub):
            for f in fs:
                rel = os.path.relpath(os.path.join(dp, f), sub).replace("\\", "/").lower().split("/")
                want = inner.lower().split("/")
                n = 0
                while n < min(len(rel), len(want)) and rel[-1 - n] == want[-1 - n]:
                    n += 1
                if n and (best is None or n > best[0]):
                    best = (n, os.path.join(dp, f))
        return best[1] if best else None

    def save(self):
        if self.dirty:
            os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
            with open(self.cache_path, "w", encoding="utf-8") as f:
                json.dump(self.cache, f)
            self.dirty = False


# ---------------------------------------------------------------- what a file is

def package_key(inner):
    """The package an inner path belongs to (lowercase, no extension), or None for non-package files."""
    p = inner.lower()
    if not p.endswith((".uasset", ".umap", ".uexp", ".ubulk", ".uptnl")):
        return None
    return re.sub(r"\.(uasset|umap|uexp|ubulk|uptnl)$", "", p)


def gamedata_rel(inner):
    p = inner.replace("\\", "/")
    for top in (GAMEDATA, *OTHER_DATA):
        i = p.lower().find("/" + top)
        if i >= 0 or p.lower().startswith(top):
            return p[i + 1 + (len(top) if top == GAMEDATA else len("gamelite/")):]
    return None


def cfg_target(inner):
    """For a GameData cfg: ('patch', target cfg) or ('file', the cfg itself); None for anything else."""
    rel = gamedata_rel(inner)
    if rel is None:
        return None
    if rel.lower().startswith("modgamedata/"):  # a mod's own data: only the very same full path in two mods matters
        return ("file", inner.replace("\\", "/").lower()) if re.search(r"\.cfg(_patch_.+)?$", rel, re.I) else None
    parts = rel.split("/")
    name = parts[-1]
    m = re.match(r"(.+\.cfg)_patch_.+$", name, re.I)
    if m:
        target = m.group(1)
        # ObjPrototypes/ObjPrototypes.cfg_patch_X.cfg: the folder is named after the cfg, the cfg sits beside it
        if len(parts) >= 2 and parts[-2].lower() == target[:-4].lower():
            return "patch", "/".join(parts[:-2] + [target]).lower()
        return "patch", "/".join(parts[:-1] + [target]).lower()
    if not name.lower().endswith(".cfg"):
        return None
    if len(parts) >= 2 and parts[-2].lower().endswith("prototypes") and name.lower() != parts[-2].lower() + ".cfg":
        return "patch", "/".join(parts[:-2] + [parts[-2] + ".cfg"]).lower()
    return "file", rel.lower()


def patch_paths(text):
    """Field paths a cfg patch touches. A struct without {bpatch} replaces its node: its own path stands for all."""
    root = cfg_parse.parse(text)
    out = set()

    def walk(node, path):
        for key, val in node.items:
            p = path + (key,)
            if isinstance(val, cfg_parse.Node):
                if val.bpatch:
                    walk(val, p)
                else:
                    out.add(p)
            else:
                out.add(p)  # a field set, or removenode
    walk(root, ())
    return out


def read_order(inner):
    """Sort keys of a cfg under the two orders that fit what was seen in game: the later file wins a field.
    One: by the whole path. Two: a folder's subfolders before its own files."""
    parts = (gamedata_rel(inner) or inner).lower().split("/")
    return tuple(parts), tuple((0, p) for p in parts[:-1]) + ((1, parts[-1]),)


def last_read(a, b):
    """The entry whose cfg is read later, or None when the two possible orders disagree."""
    ka, kb = read_order(a["inner"]), read_order(b["inner"])
    later = {ka[i] > kb[i] for i in range(2)}
    return None if len(later) == 2 else (a if later.pop() else b)


def overlap(a, b):
    """Paths of `a` and `b` that touch the same field (one is a prefix of the other)."""
    hits = set()
    for x in a:
        for y in b:
            n = min(len(x), len(y))
            if x[:n] == y[:n]:
                hits.add(x if len(x) >= len(y) else y)
    return hits


# ---------------------------------------------------------------- gathering mods

def gather(sources):
    """sources: [(source label, folder or file list, isYours)] -> mods {name: {containers, order, isYours, source}}."""
    mods = {}
    for label, folder, yours in sources:
        files = []
        if isinstance(folder, list):
            files = folder
        elif os.path.isdir(folder):
            for dp, _, fs in os.walk(folder):
                files += [os.path.join(dp, f) for f in fs if f.lower().endswith(CONTAINERS)]
        for path in files:
            st = stem(os.path.basename(path))
            name = mod_name_of(st)
            if isinstance(folder, str) and os.path.isdir(folder):
                rel = os.path.relpath(os.path.dirname(path), folder)
                if rel not in (".", "") and not yours:
                    name = rel.replace("\\", "/").split("/")[0]  # a mod in its own subfolder of ~mods
            m = mods.setdefault((name.lower(), label), {"name": name, "containers": [], "order": 0, "isYours": yours,
                                                        "source": label})
            m["containers"].append(path)
            m.setdefault("at", {})[path] = (os.path.relpath(path, folder) if isinstance(folder, str)
                                            and os.path.isdir(folder) else os.path.basename(path)).replace("\\", "/").lower()
            m["order"] = max(m["order"], priority(os.path.basename(path)))
    # the same mod installed and yours: keep yours (it is what you are working on)
    by_name = {}
    for (low, _), m in mods.items():
        if low in by_name and by_name[low]["isYours"]:
            continue
        by_name[low] = m
    return list(by_name.values())


def winners(entries):
    """Entries of one asset or file, the one the game uses first. At the same mount order: in a .pak the path that
    sorts last wins, in a .utoc container the one that sorts first. Between the two kinds it is not known (.pak is
    listed first)."""
    paks = sorted((e for e in entries if not is_toc(e)), key=lambda e: e["at"], reverse=True)
    tocs = sorted((e for e in entries if is_toc(e)), key=lambda e: e["at"])
    return sorted(paks + tocs, key=lambda e: -e["order"])


def is_toc(entry):
    return entry["file"].lower().endswith(".utoc")


def scan(mods, lister, only_yours=False):
    errors = []
    assets = {}   # package -> [entry]
    files = {}    # whole cfg -> [entry]
    patches = {}  # target cfg -> [entry + inner]
    counts = {}
    for m in mods:
        n = 0
        for c in m["containers"]:
            try:
                listed = lister.files(c)
            except Exception as err:  # noqa: BLE001 (one unreadable pak must not stop the scan)
                errors.append(str(err))
                continue
            for inner, sha in listed.items():
                n += 1
                entry = {"mod": m, "file": c, "inner": inner, "sha": sha, "order": priority(os.path.basename(c)),
                         "at": m.get("at", {}).get(c, os.path.basename(c).lower())}
                ct = cfg_target(inner)
                if ct and ct[0] == "patch":
                    patches.setdefault(ct[1], []).append(entry)
                    continue
                if ct and ct[0] == "file":
                    files.setdefault(ct[1], []).append(entry)
                    continue
                key = package_key(inner)
                if key and inner.lower().endswith((".uasset", ".umap")):
                    assets.setdefault(key, []).append(entry)
        counts[id(m)] = n

    conflicts = []

    def emit(kind, what, es, verdict, note, known=True):  # es: winner first; known: is it certain which one wins
        listed = [{"name": e["mod"]["name"], "file": os.path.basename(e["file"]), "order": e["order"]} for e in es]
        yours = any(e["mod"]["isYours"] for e in es)
        if only_yours and not yours:
            return
        conflicts.append({"kind": kind, "what": what, "mods": listed, "verdict": verdict, "note": note, "isYours": yours,
                          "isWinnerKnown": known})

    def distinct(entries):
        """each mod's own winning copy, winner first"""
        seen = {}
        for e in winners(entries):
            seen.setdefault(e["mod"]["name"].lower(), e)
        return list(seen.values())

    for key, entries in assets.items():
        es = distinct(entries)
        if len(es) < 2:
            continue
        shas = {e["sha"] for e in es}
        top = es
        if len(shas) == 1 and "" not in shas:
            emit("asset", key, es, "same", "Identical file in each: harmless.")
            continue
        tie = top[0]["order"] == top[1]["order"]
        hot = any(h in key for h in HOT)
        known = len({is_toc(e) for e in es if e["order"] == top[0]["order"]}) == 1
        verdict = "risky" if hot else ("tie" if tie else "wins")
        note = ((f"{top[0]['mod']['name']} wins; the others' changes to it are lost." if known else
                 "One wins and the others' changes to it are lost.")
                + ("" if not tie else " Same mount order: the path inside ~mods decides; a higher _<N>_P makes it certain."
                   if known else " Same mount order, in a .pak and in a .utoc: which one the game takes is not known.")
                + (" A heavily shared asset: merge the changes or make one mod optional." if hot else ""))
        emit("asset", key, es, verdict, note, known)

    for key, entries in files.items():
        es = distinct(entries)
        if len(es) < 2:
            continue
        if len({e["sha"] for e in es}) == 1 and es[0]["sha"]:
            emit("cfg-file", key, es, "same", "Identical file in each: harmless.")
            continue
        emit("cfg-file", key, es, "risky",
             f"The same file in each: {es[0]['mod']['name']}'s copy wins and the others' are ignored. "
             + ("Fine when that mod is an add-on meant to replace it." if "/modgamedata/" in key else
                "Ask the authors for patch files (config-files.md)."))
    # a whole-file replacement also wipes every patch's base... patches still apply on top, so no conflict there.

    with tempfile.TemporaryDirectory(prefix="zc_conflicts_") as tmp:
        for target, entries in patches.items():
            if len({e["mod"]["name"].lower() for e in entries}) < 2:
                continue
            es, same = [], {}
            for e in winners(entries):  # the very same path twice: only one copy is ever read
                same.setdefault(e["inner"].lower(), []).append(e)
            for copies in same.values():
                es.append(copies[0])
                each = distinct(copies)
                if len(each) > 1:
                    harmless = len({e["sha"] for e in each}) == 1 and each[0]["sha"]
                    emit("cfg-file", gamedata_rel(each[0]["inner"]).lower(), each, "same" if harmless else "risky",
                         "Identical file in each: harmless." if harmless else
                         f"The same file in each: {each[0]['mod']['name']}'s copy is read, the others' are not.")
            if len({e["mod"]["name"].lower() for e in es}) < 2:
                continue
            paths = []
            for e in es:
                local = lister.extract(e["file"], e["inner"], tmp)
                if not local:
                    paths.append(None)
                    continue
                try:
                    paths.append(patch_paths(cfg_parse.read_text(local)))
                except Exception as err:  # noqa: BLE001
                    errors.append(f"{e['inner']}: {err}")
                    paths.append(None)
            if any(p is None for p in paths):
                emit("cfg", target, distinct(es), "tie",
                     "Several mods patch this file; their patches could not all be read, so fields may overlap.",
                     known=False)
                continue
            for i in range(len(es)):
                for j in range(i + 1, len(es)):
                    if es[i]["mod"]["name"].lower() == es[j]["mod"]["name"].lower():
                        continue
                    last = last_read(es[i], es[j])
                    pair = [es[j], es[i]] if last is es[j] else [es[i], es[j]]
                    names = [os.path.basename(e["inner"]) for e in pair]
                    for hit in sorted(overlap(paths[i], paths[j]))[:20]:
                        emit("cfg", f"{target} › {' › '.join(hit)}", pair, "wins" if last else "tie",
                             f"Both patch this field; {pair[0]['mod']['name']} wins it: {names[0]} is read after {names[1]}."
                             if last else f"Both patch this field from different folders ({names[0]}, {names[1]}); which one "
                             "is read last is not known. Patches in the same folder are read by name.",
                             known=bool(last))

    order = {"risky": 0, "tie": 1, "wins": 2, "same": 3}
    conflicts.sort(key=lambda c: (not c["isYours"], order[c["verdict"]], c["what"]))
    out_mods = [{"name": m["name"], "files": counts.get(id(m), 0), "order": m["order"], "isYours": m["isYours"],
                 "source": m["source"]} for m in mods]
    return {"mods": sorted(out_mods, key=lambda m: (not m["isYours"], m["name"].lower())), "conflicts": conflicts,
            "errors": errors}


def your_containers(root):
    """A mod folder's packaged files: its release candidate copy, else the kit's last staged output."""
    try:
        with open(os.path.join(root, "mod.json"), encoding="utf-8-sig") as f:
            mod = json.load(f)
    except (OSError, ValueError):
        mod = {}
    rel = (mod.get("release") or {}).get("folder") or "ReleaseCandidate"
    rc = rel if os.path.isabs(rel) else os.path.join(root, rel)
    found = []
    if os.path.isdir(rc):
        found = [os.path.join(rc, f) for f in os.listdir(rc) if f.lower().endswith(CONTAINERS)]
    name = mod.get("name") or os.path.basename(os.path.normpath(root))
    if not found and KIT:
        staged = os.path.join(KIT, "Stalker2", "SavedMods", "Staged", name)
        for dp, _, fs in os.walk(staged):
            found += [os.path.join(dp, f) for f in fs if f.lower().endswith(CONTAINERS)]
    return name, found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["scan"])
    ap.add_argument("--mods", help="the game's ~mods folder (default: from the machine settings)")
    ap.add_argument("--no-installed", action="store_true", help="leave the installed mods out")
    ap.add_argument("--yours", action="append", default=[], help="a mod folder of yours (repeatable)")
    ap.add_argument("--collection", action="append", default=[], help="a folder of paks to check together (repeatable)")
    ap.add_argument("--only-yours", action="store_true", help="only conflicts a mod of yours is part of")
    ap.add_argument("--listing", help="test: a JSON file {container file name: {inner path: sha1}}")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    sources = []
    yours_names = set()
    for root in a.yours:
        name, cs = your_containers(root)
        if cs:
            sources.append((f"yours: {name}", cs, True))
            yours_names.add(name.lower())
    for c in a.collection:
        sources.append((f"collection: {c}", c, False))
    mods_dir = a.mods or (MODS_DIR if CFG.get("game") else "")
    if not a.no_installed and mods_dir:
        sources.append(("installed", mods_dir, False))
    if a.listing and not sources:
        sources.append(("test", list(json.load(open(a.listing, encoding="utf-8")).keys() - {"__text__"}), False))

    lister = Lister(a.listing)
    mods = gather(sources)
    for m in mods:
        if m["name"].lower() in yours_names:
            m["isYours"] = True
    report = scan(mods, lister, a.only_yours)
    lister.save()
    report["atMs"] = int(time.time() * 1000)
    report["sources"] = [s[0] for s in sources]
    if not sources:
        report["errors"].append("Nothing to scan: the game is not set up and no mod or collection was given.")
    if a.json:
        print(json.dumps(report))
        return 0
    for c in report["conflicts"]:
        print(f"[{c['verdict']:5}] {c['kind']:8} {c['what']}")
        for i, m in enumerate(c["mods"]):
            print(f"         {'wins ' if i == 0 else '     '}{m['name']} ({m['file']}, order {m['order']})")
        print(f"         {c['note']}")
    print(f"{len(report['mods'])} mods, {len(report['conflicts'])} conflicts")
    for e in report["errors"]:
        print("error:", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
