#!/usr/bin/env python3
"""Packs a dump's RomFS folder for the SD card: an index and the file data in
a few parts (include/o2n/romfs.h, "A packed RomFS"). A RomFS of tens of
thousands of files goes to the card as a few big files, which copies far
faster than the files one by one (over USB each file costs several
requests), and the runtime reads its index at boot instead of walking every
folder on the card. scripts/sdftp.py push-romfs packs on its own when a
RomFS has more files than a RomFS folder on the card can hold, or with
--pack.

  o2n_romfs_pack.py [--movies movies.pack] [--pictures pictures.pack]
                    [--placeholders <file>] <romfs folder> <out folder>
  o2n_romfs_pack.py --which <index> <offset>

--which names the file at an offset in the pack's data (hex with 0x): a
format 2 pack is served as one run of data, so the runtime's read log gives
offsets in "the packed RomFS's data", not file names.

<out folder> gets the index ("index") and the parts ("0", "1", ...), each
below 4 GiB (FAT32), the files' data one after the other at 16-byte aligned
offsets, a file crossing from one part into the next where it falls. The
index (format 2) ends with the RomFS metadata over that data, built here so
the console builds nothing: the runtime reads it from the index file as the
game asks for it (the idea of a RomFS image built on the PC comes from
kbdfh98uv/Ounce2NX-MKW, MIT, tools/host/o2n_romfs_image.py). The index of a
pack with holes (below) has their list and no metadata. Also
.o2n-pack.json, the record of the folder it was made from (each file's path,
size and date): a run over an unchanged folder writes nothing, and one over
a pack of an older index format writes only the index. Every part is
written as <name>.o2n-part and renamed when complete, the index last, so a
pack that stopped part way has no index and is never taken for a whole one.

--movies (o2n_movies.py) and --pictures (o2n_pictures.py) name packs made
from this RomFS: their files take the originals' place, which are left out. A
picture file gets its new size. A movie keeps the length of the old one, and
what the new one leaves of it is a hole: zero, and not stored. --placeholders
(o2n_placeholders.py) takes the game's own shaders out of its archives, which
leaves holes too. The replaced files' data comes last, so that other packs
change the last parts only.

The pack is a copy of the dump: game data, keep it outside the tree.
Exits 0 when done, 1 on an error, 2 on wrong usage."""

import bisect
import functools
import hashlib
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "scripts")]
from o2n_card import mac_file  # noqa: E402

MAGIC = b"O2NRPAK1"       # O2N_ROMFS_PACK_MAGIC (format 1: no metadata; still read)
MAGIC2 = b"O2NRPAK2"      # O2N_ROMFS_PACK_MAGIC2 (format 2; written for a pack without holes)
MAGIC_HOLES = MAGIC2      # O2N_ROMFS_PACK_MAGIC_HOLES (format 1 with holes: the parts' sizes
#                           add up to less than the data's; written for a pack with holes)
META_HEADER = 32          # O2N_ROMFS_PACK_META
HOLES_MAX = 16384         # O2N_ROMFS_PACK_HOLES_MAX
HOLE_MIN = 0x1000         # fewer zeros than this are stored: a read costs more than they do
DIR_FLAG = 1              # O2N_ROMFS_PACK_DIR
MAX_ENTRIES = 1 << 20     # O2N_ROMFS_PACK_MAX_ENTRIES
PART_MAX = 64             # O2N_ROMFS_PART_MAX
PART_SIZE = 0xFFFF0000    # the parts' size (as sdftp.py's parts of big files), the last shorter
PATH_MAX = 0x300          # O2N_ROMFS_PATH_MAX: a path is shorter
ALIGN = 16
INDEX = "index"           # O2N_ROMFS_PACK_INDEX
RECORD = ".o2n-pack.json"
CHUNK = 8 << 20


class Error(Exception):
    pass


def tree(src, skip=()):
    """The files and empty folders of src in the runtime's order: [(path
    relative to src, size, date in ns, is a folder)]; files named in skip
    and macOS' own left out (a folder with nothing else counts as empty)."""
    out = []
    for dirpath, dirs, names in os.walk(src):
        dirs.sort()
        names = [n for n in names if n not in skip and not mac_file(dirpath, n)]
        rel_dir = os.path.relpath(dirpath, src).replace(os.sep, "/")
        if not dirs and not names and rel_dir != ".":
            st = os.stat(dirpath)
            out.append((rel_dir, 0, st.st_mtime_ns, True))
        for n in sorted(names):
            path = os.path.join(dirpath, n)
            st = os.stat(path)
            rel = os.path.relpath(path, src).replace(os.sep, "/")
            out.append((rel, st.st_size, st.st_mtime_ns, False))
    out.sort(key=lambda e: e[0])
    for rel, _, _, _ in out:
        if len(rel.encode("utf-8")) >= PATH_MAX:
            raise Error("%s: the path is %d bytes, a RomFS path at most %d" %
                        (rel, len(rel.encode("utf-8")), PATH_MAX - 1))
    if len(out) > MAX_ENTRIES:
        raise Error("%d files and folders, a packed RomFS holds at most %d" %
                    (len(out), MAX_ENTRIES))
    return out


def movie_end(o2n_movies, d, length):
    """How much of the old movie there was, from the start d of the new one
    (length bytes in the pack): its Segment runs to the old one's end
    (o2n_movies.py fill_to). None for one in a scrambled archive
    (archive_movies)."""
    try:
        _, _, data, size, unknown = o2n_movies.segment(d)
    except (o2n_movies.Error, IndexError):
        return None
    return None if unknown or data + size < length else data + size


def archive_movies(o2n_movies, src, log):
    """{(file, offset): the archive's entry} of the movies inside src's
    scrambled archives (tools/shaders/o2n_cra.py). {} without the game's
    modules, which hold the file table: those movies keep their old length
    in the data then."""
    try:
        found = o2n_movies.find_movies(src, o2n_movies.saved_modules(src, []))
    except (o2n_movies.Error, o2n_movies.o2n_cra.Error) as e:
        log("romfs pack: the old movies' rest is kept: %s" % e)
        return {}
    return {(m.romfs_file, m.offset): m.entry for m in found if m.entry}


def check_block(o2n_movies, pack, r, path, entry):
    """The last block of the range r of pack for the case that zeros follow
    it, up to the last whole block of the archive's file entry: the range
    ends with a block of o2n_movies.py cra_range that keeps the file's
    checksum, made for the old movie's rest there. path: the archive."""
    cra = o2n_movies.o2n_cra
    _i, name, size, off, _want = entry
    with open(pack, "rb") as f:
        f.seek(r["at"])
        plain, total = cra.unscramble(name, f.read(r["length"]))
    w = cra.sum_word(name)
    word = struct.unpack_from("<Q", plain, len(plain) - 16 + 8 * w)[0]
    other = struct.unpack_from("<Q", plain, len(plain) - 8 - 8 * w)[0]
    if movie_end(o2n_movies, plain[:0x1000], len(plain)) != size or other:
        raise Error("%s: the movie at 0x%x of %s does not end with a checksum block" %
                    (pack, off, r["path"]))
    return cra.last_block(entry, total - word, size // 16 - len(plain) // 16, path)


def replacements(src, movies=None, pictures=None, placeholders=None, log=print):
    """What the packs put in place of src's files: {path: (new size, pieces,
    what tells one pack from another)}, pieces a list of (file, a function
    that gives the bytes, or None for zeros, offset in it, length) that make
    up the new file. Error for a pack made from another RomFS."""
    out, edits = {}, {}  # edits: {path: [size, [(start, end, pieces)], [stamps]]}
    if movies or pictures:
        import o2n_movies
        import o2n_pictures
        try:
            converted_files(o2n_movies, o2n_pictures, src, movies, pictures, log, out, edits)
        except (o2n_movies.Error, o2n_pictures.Error) as e:
            raise Error(str(e))
    if placeholders:
        import o2n_placeholders
        try:
            changed, files, stamp = o2n_placeholders.read(src, placeholders)
        except o2n_placeholders.Error as e:
            raise Error(str(e))
        for rel, (size, rows) in changed.items():
            e = edits.setdefault(rel, [size, [], []])
            # A file of an archive that has new pictures too: in one change.
            mine = {(off, off + old) for off, old, _, _ in rows}
            e[1] = [c for c in e[1] if c[:2] not in mine]
            e[1] += [(off, off + old, [(placeholders, at, new), (None, 0, old - new)])
                     for off, old, at, new in rows]
            e[2].append(stamp)
        for rel, (at, new) in files.items():
            was = out.get(rel)
            out[rel] = (new, [(placeholders, at, new)], [was[2], stamp] if was else stamp)
    for rel, (size, changes, stamps) in edits.items():
        if rel in out:
            raise Error("%s is in two packs" % rel)
        path = os.path.join(src, *rel.split("/"))
        pieces, at = [], 0
        for off, end, new in sorted(changes, key=lambda c: c[0]):
            if off < at or end > size:
                raise Error("%s: the packs change the same place (0x%x)" % (rel, off))
            pieces += [(path, at, off - at)] + new
            at = end
        pieces.append((path, at, size - at))
        out[rel] = (size, [p for p in pieces if p[2]], stamps[0] if len(stamps) == 1 else stamps)
    return out


def converted_files(o2n_movies, o2n_pictures, src, movies, pictures, log, out, edits):
    """replacements for the packs of converted files."""

    def stamp(pack):
        st = os.stat(pack)
        return st.st_size, st.st_mtime_ns

    def original(rel, size, pack):
        path = os.path.join(src, *rel.split("/"))
        if not os.path.isfile(path) or os.path.getsize(path) != size:
            raise Error("%s was made from other game files (%s): make it again" % (pack, rel))
        return path

    if pictures:
        for rel, old, new, at in o2n_pictures.read_pack(pictures):
            original(rel, old, pictures)
            out[rel] = (new, [(pictures, at, new)], stamp(pictures))
        for rel, size, off, old, new, at in o2n_pictures.read_places(pictures, src):
            e = edits.setdefault(rel, [size, [], []])
            e[1].append((off, off + old, [(pictures, at, new), (None, 0, old - new)]))
            if stamp(pictures) not in e[2]:
                e[2].append(stamp(pictures))
    if movies:
        ranges, inside = {}, None
        for r in o2n_movies.read_pack(movies):
            ranges.setdefault(r["path"], []).append(r)
        for rel, rs in ranges.items():
            size = rs[0]["file_size"]
            path = original(rel, size, movies)
            changes, at = [], 0
            for r in rs:
                off, n = r["offset"], r["length"]
                with open(path, "rb") as f:
                    f.seek(off)
                    head = f.read(min(n, o2n_movies.CHECK))
                if off < at or off + n > size or o2n_movies.fnv64(head) != r["check"]:
                    raise Error("%s was made from other game files (%s): make it again" %
                                (movies, rel))
                with open(movies, "rb") as f:
                    f.seek(r["at"])
                    whole = movie_end(o2n_movies, f.read(min(n, 0x1000)), n)
                new = [(movies, r["at"], n)]
                if whole is None:
                    if inside is None:
                        inside = archive_movies(o2n_movies, src, log)
                    entry, whole = inside.get((rel, off)), n
                    end = entry[2] // 16 * 16 if entry else 0
                    if n % 16 == 0 and end - n >= HOLE_MIN:
                        whole = end
                        new = [(movies, r["at"], n - 16), (functools.partial(
                            check_block, o2n_movies, movies, r, path, entry), 0, 16)]
                if off + whole > size:
                    raise Error("%s: a movie runs past the end of %s" % (movies, rel))
                changes.append((off, off + whole, new + [(None, 0, whole - n)]))
                at = off + whole
            e = edits.setdefault(rel, [size, [], []])
            e[1] += changes
            e[2].append(stamp(movies))


def digest(entries, replace=None):
    h = hashlib.sha256()
    for rel, size, mtime, is_dir in entries:
        h.update(("%s\0%d\0%d\0%d\n" % (rel, size, mtime, is_dir)).encode("utf-8"))
    for rel, (size, pieces, stamp) in sorted((replace or {}).items()):
        h.update(("%s\0%d\0%r\0%r\n" % (rel, size, [p[1:] for p in pieces], stamp)).encode("utf-8"))
    return h.hexdigest()


def layout(entries):
    """layout_holes of the folder as it is, which has no holes: (offset of
    each entry in the data, the data's size, the parts' sizes)."""
    return layout_holes(entries)[:3]


def layout_holes(entries, replace=None):
    """(offset of each entry in the data, the data's size, the parts' sizes,
    the holes: [(offset in the data, length)], at most HOLES_MAX, the largest
    ones). Replaced files come last."""
    replace = replace or {}
    offs, at, holes = [0] * len(entries), 0, []
    files = [i for i, e in enumerate(entries) if not e[3]]
    for i in sorted(files, key=lambda i: entries[i][0] in replace):
        at = (at + ALIGN - 1) // ALIGN * ALIGN
        offs[i] = at
        rel, size = entries[i][:2]
        if rel in replace:
            size, p = replace[rel][0], at
            for path, _, n in replace[rel][1]:
                if path is None and n >= HOLE_MIN:
                    holes.append((p, n))
                p += n
        at += size
    total = max(at, ALIGN)  # at least one part, and parts are never empty
    if len(holes) > HOLES_MAX:
        holes = sorted(sorted(holes, key=lambda h: -h[1])[:HOLES_MAX])
    stored = total - sum(n for _, n in holes)
    sizes = [min(PART_SIZE, stored - k) for k in range(0, stored, PART_SIZE)]
    if len(sizes) > PART_MAX:
        raise Error("%d parts of data, the runtime reads at most %d" % (len(sizes), PART_MAX))
    return offs, total, sizes, holes


def romfs_buckets(n):
    """o2n_romfs_buckets: a hash table's bucket count for n entries."""
    if n < 3:
        return 3
    if n < 19:
        return n | 1
    while any(n % p == 0 for p in (2, 3, 5, 7, 11, 13, 17)):
        n += 1
    return n


def romfs_hash(parent, name):
    """o2n_romfs_hash: of an entry's name (bytes) and its parent's entry offset."""
    h = parent ^ 123456789
    for b in name:
        h = ((h >> 5) | (h << 27)) & 0xFFFFFFFF
        h ^= b
    return h


def romfs_meta(entries, offs):
    """The four RomFS tables over the pack's data, as o2n_romfs_build makes
    them from the same entries (src/common/romfs.c), with each file's data at
    its offset in the data: (directory hash, directory table, file hash, file
    table, directory count, file count)."""
    empty = 0xFFFFFFFF
    files, dirs = [], {b""}
    for (rel, size, _, is_dir), off in zip(entries, offs):
        p = rel.encode("utf-8")
        parts = p.split(b"/")
        for k in range(1, len(parts)):
            dirs.add(b"/" + b"/".join(parts[:k]))
        if is_dir:
            dirs.add(b"/" + p)
        else:
            files.append((b"/" + p, size, off))
    dirs = sorted(dirs)
    files.sort()
    for a, b in zip(files, files[1:]):
        if a[0] == b[0]:
            raise Error("%s: twice in the RomFS" % a[0].decode("utf-8", "replace"))
    dir_set = set(dirs)
    for f in files:
        if f[0] in dir_set:
            raise Error("%s: a file and a directory" % f[0].decode("utf-8", "replace"))

    def leaf(p):
        return p.rpartition(b"/")[2]

    def parent(p):
        return p.rpartition(b"/")[0]

    def pad4(n):
        return (n + 3) & ~3

    dir_off, at = {}, 0
    for d in dirs:
        dir_off[d] = at
        at += 0x18 + pad4(len(leaf(d)))
    dir_table = bytearray(at)
    file_off, at = [], 0
    for p, _, _ in files:
        file_off.append(at)
        at += 0x20 + pad4(len(leaf(p)))
    file_table = bytearray(at)
    if len(dir_table) + len(file_table) + 4 * (romfs_buckets(len(dirs)) +
                                               romfs_buckets(len(files))) > 0xFFFFFFFF:
        raise Error("the RomFS metadata is too large")
    # Children in path order: the first child the smallest.
    child, first_file, dsib, fsib = {}, {}, {}, [empty] * len(files)
    for i in range(len(files) - 1, -1, -1):
        par = parent(files[i][0])
        fsib[i] = first_file.get(par, empty)
        first_file[par] = file_off[i]
    for d in reversed(dirs[1:]):
        par = parent(d)
        dsib[d] = child.get(par, empty)
        child[par] = dir_off[d]
    fbk = romfs_buckets(len(files))
    fhash = [empty] * fbk
    for i, (p, size, off) in enumerate(files):
        name = leaf(p)
        par = dir_off[parent(p)]
        b = romfs_hash(par, name) % fbk
        struct.pack_into("<IIQQII", file_table, file_off[i], par, fsib[i], off, size, fhash[b],
                         len(name))
        file_table[file_off[i] + 0x20:file_off[i] + 0x20 + len(name)] = name
        fhash[b] = file_off[i]
    dbk = romfs_buckets(len(dirs))
    dhash = [empty] * dbk
    for d in dirs:
        name = leaf(d)
        par = dir_off[parent(d)] if d else 0
        b = romfs_hash(par, name) % dbk
        struct.pack_into("<6I", dir_table, dir_off[d], par, dsib.get(d, empty),
                         child.get(d, empty), first_file.get(d, empty), dhash[b], len(name))
        dir_table[dir_off[d] + 0x18:dir_off[d] + 0x18 + len(name)] = name
        dhash[b] = dir_off[d]
    return (struct.pack("<%dI" % dbk, *dhash), bytes(dir_table),
            struct.pack("<%dI" % fbk, *fhash), bytes(file_table), len(dirs), len(files))


def index_bytes(entries, offs, total, sizes, holes=()):
    """The index. Without holes, format 2: header, entries, then the RomFS
    metadata. With holes, format 1 with their list after the part sizes: the
    console builds the RomFS of such a pack from its entries."""
    if holes:
        out = bytearray(MAGIC_HOLES + struct.pack("<IIQ", len(entries), len(sizes), total))
        for s in sizes:
            out += struct.pack("<Q", s)
        out += struct.pack("<II", len(holes), 0)
        for hole in holes:
            out += struct.pack("<QQ", *hole)
        for (rel, size, _, is_dir), off in zip(entries, offs):
            out += bytes(-len(out) % 8)
            p = rel.encode("utf-8")
            out += struct.pack("<QQHH", off, 0 if is_dir else size, DIR_FLAG if is_dir else 0,
                               len(p))
            out += p
        return bytes(out)
    body = bytearray()
    head = len(MAGIC2) + 16 + 8 * len(sizes) + META_HEADER
    for (rel, size, _, is_dir), off in zip(entries, offs):
        body += bytes(-(head + len(body)) % 8)
        p = rel.encode("utf-8")
        body += struct.pack("<QQHH", off, 0 if is_dir else size, DIR_FLAG if is_dir else 0, len(p))
        body += p
    body += bytes(-(head + len(body)) % 16)
    dh, dt, fh, ft, ndirs, nfiles = romfs_meta(entries, offs)
    out = bytearray(MAGIC2 + struct.pack("<IIQ", len(entries), len(sizes), total))
    for s in sizes:
        out += struct.pack("<Q", s)
    out += struct.pack("<QIIIIII", head + len(body), len(dh), len(dt), len(fh), len(ft), ndirs,
                       nfiles)
    out += body
    for t in (dh, dt, fh, ft):
        out += t
    return bytes(out)


def parts_up_to_date(out, src, tree_digest, sizes):
    """Whether out holds the parts of a pack of this tree (its index aside)."""
    try:
        with open(os.path.join(out, RECORD)) as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return False
    if (rec.get("source") != os.path.abspath(src) or rec.get("tree") != tree_digest or
            rec.get("parts") != sizes):
        return False
    return all(os.path.getsize(os.path.join(out, str(k))) == s if os.path.isfile(
        os.path.join(out, str(k))) else False for k, s in enumerate(sizes))


def index_up_to_date(out, data):
    try:
        with open(os.path.join(out, INDEX), "rb") as f:
            return f.read() == data
    except OSError:
        return False


def write_index(out, data):
    tmp = os.path.join(out, INDEX + ".o2n-part")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, os.path.join(out, INDEX))


def plan(src, skip=()):
    """What a pack of src (without the files named in skip) holds, without
    writing it: (part sizes, index bytes, the parts as PackPart)."""
    if not os.path.isdir(src):
        raise Error("%s is not a folder" % src)
    entries = tree(src, skip)
    offs, total, sizes = layout(entries)
    files = [(os.path.join(src, rel), size, off)
             for (rel, size, _, is_dir), off in zip(entries, offs) if not is_dir and size]
    parts = [PackPart(files, k * PART_SIZE, s) for k, s in enumerate(sizes)]
    return sizes, index_bytes(entries, offs, total, sizes), parts


class PackPart:
    """One part of a pack read straight from the RomFS folder, as build
    would write it: the files at their offsets, zeros between them. For a
    copy that needs no room for the pack (scripts/o2n_card.py reads it as a
    file)."""

    def __init__(self, files, start, size):
        self.files, self.start, self.size = files, start, size
        self.starts = [off for _, _, off in files]

    def __repr__(self):
        return "<pack part at %d, %d bytes>" % (self.start, self.size)

    def open(self):
        return PackPartReader(self)


class PackPartReader:
    def __init__(self, part):
        self.p, self.pos, self.f, self.fi = part, 0, None, -1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.f:
            self.f.close()
            self.f = None

    def seek(self, pos, whence=0):
        self.pos = pos if whence == 0 else self.pos + pos if whence == 1 else self.p.size + pos
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n=-1):
        left = self.p.size - self.pos
        n = left if n is None or n < 0 else min(n, left)
        out = bytearray()
        while n > 0:
            at = self.p.start + self.pos
            i = bisect.bisect_right(self.p.starts, at) - 1
            path, size, off = self.p.files[i] if i >= 0 else (None, 0, 0)
            if i >= 0 and at < off + size:
                if self.fi != i:
                    self.close()
                    self.f, self.fi = open(path, "rb"), i
                k = min(n, off + size - at)
                self.f.seek(at - off)
                b = self.f.read(k)
                if len(b) != k:
                    raise Error("%s changed while it was sent" % path)
            else:
                nxt = self.p.starts[i + 1] if i + 1 < len(self.p.starts) else self.p.start + self.p.size
                k = min(n, nxt - at)
                b = bytes(k)
            out += b
            self.pos += k
            n -= k
        return bytes(out)


class Parts:
    """The data written to the part files of out, sizes long."""

    def __init__(self, out, sizes, log, hear=None):
        self.out, self.sizes, self.log, self.hear = out, sizes, log, hear
        self.k, self.left, self.f = -1, 0, None

    def write(self, buf):
        view = memoryview(buf)
        while len(view):
            if self.f is None:
                self.k += 1
                self.left = self.sizes[self.k]
                self.f = open(os.path.join(self.out, "%d.o2n-part" % self.k), "wb")
            n = min(self.left, len(view))
            self.f.write(view[:n])
            if self.hear:
                self.hear(n)
            view = view[n:]
            self.left -= n
            if not self.left:
                self.f.close()
                self.f = None
                os.replace(os.path.join(self.out, "%d.o2n-part" % self.k),
                           os.path.join(self.out, str(self.k)))
                self.log("romfs pack: part %d done (%d of %d)" %
                         (self.k, self.k + 1, len(self.sizes)))

    def zeros(self, n):
        while n:
            self.write(bytes(min(n, CHUNK)))
            n -= min(n, CHUNK)

    def copy(self, path, at, n):
        with open(path, "rb") as f:
            f.seek(at)
            while n:
                buf = f.read(min(n, CHUNK))
                if not buf:
                    raise Error("%s changed while it was packed" % path)
                self.write(buf)
                n -= len(buf)

    def close(self):
        if self.f:
            self.f.close()


def build(src, out, log=print, skip=(), movies=None, pictures=None, placeholders=None,
          hear=None):
    """Packs src (without the files named in skip) into out, with the files
    of the packs movies and pictures in place of its own and without the
    shaders placeholders takes out, unless out holds that pack already: a
    pack of the same tree whose index has an older format gets only its
    index written again. hear(n), when given, is told each n bytes written.
    Returns (part sizes, written: whether anything was written)."""
    if not os.path.isdir(src):
        raise Error("%s is not a folder" % src)
    entries = tree(src, skip)
    replace = replacements(src, movies, pictures, placeholders, log)
    offs, total, sizes, holes = layout_holes(entries, replace)
    tree_digest = digest(entries, replace)
    entries = [(rel, replace[rel][0] if rel in replace else size, date, is_dir)
               for rel, size, date, is_dir in entries]
    index = index_bytes(entries, offs, total, sizes, holes)
    if parts_up_to_date(out, src, tree_digest, sizes):
        if index_up_to_date(out, index):
            return sizes, False
        # An index of an older format beside the same parts: only it changes.
        write_index(out, index)
        log("romfs pack: %s/%s written again (%s); the parts are unchanged" %
            (out, INDEX, "with its holes" if holes else "format 2"))
        return sizes, True
    os.makedirs(out, exist_ok=True)
    # The index goes first, so no stale index stays beside new parts.
    for n in (INDEX, RECORD):
        try:
            os.unlink(os.path.join(out, n))
        except FileNotFoundError:
            pass
    files = sorted((off, rel, size) for (rel, size, _, is_dir), off in zip(entries, offs)
                   if not is_dir)
    log("romfs pack: %d files%s, %.2f GiB -> %s (%d part%s)" %
        (len(files), ", %d of them changed" % len(replace) if replace else "",
         sum(sizes) / (1 << 30), out, len(sizes), "" if len(sizes) == 1 else "s"))
    w, pos = Parts(out, sizes, log, hear), 0  # pos: the offset in the data
    left_out = {off for off, _ in holes}
    try:
        for off, rel, size in files:
            w.zeros(off - pos)
            pos = off
            whole = [(os.path.join(src, *rel.split("/")), 0, size)]
            for path, at, n in replace[rel][1] if rel in replace else whole:
                if callable(path):
                    w.write(path())
                elif path is not None:
                    w.copy(path, at, n)
                elif pos not in left_out:
                    w.zeros(n)
                pos += n
        w.zeros(total - pos)
    finally:
        w.close()
    for name in os.listdir(out):
        if name.isdigit() and int(name) >= len(sizes):
            os.unlink(os.path.join(out, name))  # a part of an earlier, larger pack
    write_index(out, index)
    with open(os.path.join(out, RECORD), "w") as f:
        json.dump({"source": os.path.abspath(src), "tree": tree_digest, "parts": sizes}, f)
    return sizes, True


def read_index(path, with_meta=False):
    """(part sizes, [(path, offset, size, is a folder)]) of an index, and
    with with_meta its RomFS metadata (the four tables' bytes, the directory
    and file counts; None for format 1); Error for a damaged one."""
    sizes, out, _, meta = parse_index(path)
    return (sizes, out, meta) if with_meta else (sizes, out)


def read_whole_index(path):
    """(part sizes, [(path, offset, size, is a folder)], [(offset, length)
    of each hole]) of an index; Error for a damaged one."""
    return parse_index(path)[:3]


def parse_index(path):
    """(part sizes, entries, holes, RomFS metadata) of an index, as
    read_index and read_whole_index give them. The same checks as the
    runtime's parser."""
    with open(path, "rb") as f:
        d = f.read()
    if len(d) < 0x18 or d[:8] not in (MAGIC, MAGIC2):
        raise Error("%s: not a packed RomFS index" % path)
    count, nparts, total = struct.unpack_from("<IIQ", d, 8)
    if not 0 < nparts <= PART_MAX or len(d) < 0x18 + 8 * nparts or count > MAX_ENTRIES:
        raise Error("%s: bad counts" % path)
    sizes = list(struct.unpack_from("<%dQ" % nparts, d, 0x18))
    # The second magic: format 2 when nothing is left out of the parts, else
    # format 1 with holes.
    v2 = d[:8] == MAGIC2 and sum(sizes) == total
    head = 0x18 + 8 * nparts + (META_HEADER if v2 else 0)
    if len(d) < head:
        raise Error("%s: bad counts" % path)
    at, holes, last = 0x18 + 8 * nparts, [], -1
    if d[:8] == MAGIC_HOLES and not v2:
        n = struct.unpack_from("<I", d, at)[0] if len(d) >= at + 8 else 0
        at += 8
        if not 0 < n <= HOLES_MAX or len(d) < at + 16 * n:
            raise Error("%s: bad hole list" % path)
        for _ in range(n):
            off, length = struct.unpack_from("<QQ", d, at)
            if off <= last or not length or off + length > total:
                raise Error("%s: a hole out of place" % path)
            holes.append((off, length))
            last = off + length
            at += 16
    if (sum(sizes) + sum(n for _, n in holes) != total or
            any(not 0 < s < 1 << 32 for s in sizes)):
        raise Error("%s: the part sizes do not add up" % path)
    first, end, meta = at, len(d), None
    if v2:
        meta_off, *tables = struct.unpack_from("<Q4I", d, 0x18 + 8 * nparts)
        ndirs, nfiles = struct.unpack_from("<II", d, 0x18 + 8 * nparts + 24)
        if (meta_off % 16 or meta_off < head or meta_off + sum(tables) != len(d) or
                any(t % 4 for t in tables) or not ndirs or nfiles > count or
                tables[0] != 4 * romfs_buckets(ndirs) or tables[2] != 4 * romfs_buckets(nfiles) or
                tables[1] < 0x18 * ndirs or tables[3] < 0x20 * nfiles):
            raise Error("%s: bad RomFS metadata" % path)
        end, at, cut = meta_off, meta_off, []
        for t in tables:
            cut.append(d[at:at + t])
            at += t
        meta = (*cut, ndirs, nfiles)
    at, out = head if v2 else first, []
    for i in range(count):
        at += -at % 8
        if at + 20 > end:
            raise Error("%s: entry %d is cut short" % (path, i))
        off, size, flags, n = struct.unpack_from("<QQHH", d, at)
        if at + 20 + n > end:
            raise Error("%s: entry %d is cut short" % (path, i))
        rel = d[at + 20:at + 20 + n].decode("utf-8")
        is_dir = bool(flags & DIR_FLAG)
        if (flags & ~DIR_FLAG or not rel or len(rel.encode("utf-8")) != n or
                (is_dir and (off or size)) or (not is_dir and off + size > total)):
            raise Error("%s: entry %d is damaged" % (path, i))
        out.append((rel, off, size, is_dir))
        at += 20 + n
    if at > end or end - at > (15 if v2 else 0) or any(d[at:end]):
        raise Error("%s: bytes after the last entry" % path)
    return sizes, out, holes, meta


def which(index, off):
    """The file holding byte off of the pack's data: (path, offset in it,
    size), or None in padding."""
    _, entries = read_index(index)
    files = sorted((o, size, rel) for rel, o, size, is_dir in entries if not is_dir)
    i = bisect.bisect_right([f[0] for f in files], off) - 1
    if i >= 0 and off < files[i][0] + files[i][1]:
        return files[i][2], off - files[i][0], files[i][1]
    return None


def main(argv):
    if len(argv) == 3 and argv[0] == "--which":
        try:
            hit = which(argv[1], int(argv[2], 0))
        except (Error, OSError, ValueError) as e:
            print("o2n_romfs_pack: error: %s" % e, file=sys.stderr)
            return 1
        print("%s +0x%x of 0x%x bytes" % hit if hit else "padding between files")
        return 0
    packs = {}
    while len(argv) > 2 and argv[0] in ("--movies", "--pictures", "--placeholders"):
        packs[argv[0][2:]] = argv[1]
        argv = argv[2:]
    if len(argv) != 2 or argv[0].startswith("--"):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        sizes, written = build(argv[0], argv[1], **packs)
    except (Error, OSError) as e:
        print("o2n_romfs_pack: error: %s" % e, file=sys.stderr)
        return 1
    if not written:
        print("romfs pack: %s is up to date (%d part%s)" %
              (argv[1], len(sizes), "" if len(sizes) == 1 else "s"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
