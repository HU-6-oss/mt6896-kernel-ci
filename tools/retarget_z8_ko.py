#!/usr/bin/env python3
"""Retarget freshly built Mali r54 .ko files to the iQOO Z8 (5.10.246 vivo).

The Z8 kernel enforces vermagic (including the vivo token) and CONFIG_MODVERSIONS.
We compile against Z8's own kheaders, then rewrite each module's __versions
section from the CRC table extracted from Z8's stock modules, plus the export
CRCs of the other modules built in the same run (module-to-module ABI stays
self-consistent).  Symbols with no CRC anywhere keep no entry (same as the
proven K60E retarget: not version-checked by the loader).

Usage:
  retarget_z8_ko.py --crc data/z8-crc-baseline.json \
      --vermagic "5.10.246-android12-9-gcfd3430d0090-dirty SMP preempt mod_unload modversions vivo aarch64" \
      foo/mali_kbase_mt6895.ko foo/mali_mgm.ko ...

Options:
  --verify   only verify (no writes)
  --report   print full symbol report
"""
import argparse
import json
import os
import struct
import sys

MODVERSION_SIZE = 64


def elf_sections(d):
    assert d[:4] == b'\x7fELF' and d[4] == 2, 'not ELF64'
    e_shoff, = struct.unpack_from('<Q', d, 0x28)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from('<HHH', d, 0x3a)
    shs = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        vals = struct.unpack_from('<IIQQQQIIQQ', d, off)
        shs.append(dict(idx=i, hdr=off, name=vals[0], type=vals[1], flags=vals[2],
                        addr=vals[3], off=vals[4], size=vals[5], link=vals[6],
                        info=vals[7], align=vals[8], entsize=vals[9]))
    strsec = shs[e_shstrndx]
    names = d[strsec['off']:strsec['off'] + strsec['size']]
    for s in shs:
        s['sname'] = names[s['name']:].split(b'\0')[0].decode('utf-8', 'replace')
    return shs


def get_sec(d, name):
    return next(s for s in elf_sections(d) if s['sname'] == name)


def read_symtab(d):
    sec = get_sec(d, '.symtab')
    strsec = elf_sections(d)[sec['link']]
    strs = d[strsec['off']:strsec['off'] + strsec['size']]
    out = []
    for i in range(sec['size'] // 24):
        o = sec['off'] + i * 24
        st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from('<IBBHQQ', d, o)
        e = strs.find(b'\0', st_name)
        out.append(dict(name=strs[st_name:e].decode('utf-8', 'replace'),
                        bind=st_info >> 4, type=st_info & 0xf,
                        shndx=st_shndx, value=st_value))
    return out


def read_versions(d):
    sec = get_sec(d, '__versions')
    out = []
    for i in range(sec['size'] // MODVERSION_SIZE):
        o = sec['off'] + i * MODVERSION_SIZE
        crc, = struct.unpack_from('<Q', d, o)
        name = d[o + 8:o + 64].split(b'\0')[0].decode('utf-8', 'replace')
        out.append((crc & 0xffffffff, name))
    return out


def read_vermagic(d):
    sec = get_sec(d, '.modinfo')
    for kv in d[sec['off']:sec['off'] + sec['size']].split(b'\0'):
        if kv.startswith(b'vermagic='):
            return kv.split(b'=', 1)[1].decode()
    return ''


def exports_of(d):
    out = {}
    for s in read_symtab(d):
        if s['name'].startswith('__crc_') and s['shndx'] == 0xfff1 and s['bind'] == 1:
            out[s['name'][6:]] = s['value'] & 0xffffffff
    return out


def undefined_of(d):
    skip = {'__this_module'}
    out = []
    for s in read_symtab(d):
        if s['shndx'] == 0 and s['bind'] == 1 and s['name'] and s['name'] not in skip:
            out.append(s['name'])
    return sorted(set(out))


def rewrite_versions(d, entries):
    """Move __versions to EOF with the given [(crc, name)] list."""
    buf = bytearray(d)
    sec = get_sec(buf, '__versions')
    blob = bytearray()
    for crc, name in entries:
        nb = name.encode()[:55]
        blob += struct.pack('<Q56s', crc & 0xffffffff, nb)
    at = (len(buf) + 7) & ~7
    buf.extend(b'\0' * (at - len(buf)))
    buf.extend(blob)
    struct.pack_into('<Q', buf, sec['hdr'] + 0x18, at)   # sh_offset
    struct.pack_into('<Q', buf, sec['hdr'] + 0x20, len(blob))  # sh_size
    return bytes(buf)


def patch_modinfo(d, vermagic):
    buf = bytearray(d)
    sec = get_sec(buf, '.modinfo')
    strings = buf[sec['off']:sec['off'] + sec['size']].split(b'\0')
    keep = [x for x in strings if x and not x.startswith(b'vermagic=')]
    fresh = b''.join(x + b'\0' for x in keep) + b'vermagic=' + vermagic.encode() + b'\0'
    fresh += b'\0' * ((8 - len(fresh) % 8) % 8)
    at = (len(buf) + 7) & ~7
    buf.extend(b'\0' * (at - len(buf)))
    buf.extend(fresh)
    struct.pack_into('<Q', buf, sec['hdr'] + 0x18, at)
    struct.pack_into('<Q', buf, sec['hdr'] + 0x20, len(fresh))
    return bytes(buf)


CFI_THUNKS = [
    'debugfs_attr_read', 'debugfs_attr_write', 'default_llseek',
    'dma_fence_default_wait', 'generic_file_llseek', 'no_llseek',
    'param_get_int', 'param_get_uint', 'seq_lseek', 'seq_read',
    'simple_attr_release', 'simple_open', 'single_release',
    'trace_event_raw_init', 'trace_event_reg',
]


def symtab_raw(d):
    """Return [(name, shndx, info)] in raw symtab index order."""
    sec = get_sec(d, '.symtab')
    strsec = elf_sections(d)[sec['link']]
    strs = d[strsec['off']:strsec['off'] + strsec['size']]
    out = []
    for i in range(sec['size'] // 24):
        o = sec['off'] + i * 24
        st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from('<IBBHQQ', d, o)
        e = strs.find(b'\0', st_name)
        out.append((strs[st_name:e].decode('utf-8', 'replace'), st_shndx, st_info))
    return out


def redirect_cfi_thunks(d):
    """Point ABS64 relocations for address-taken kernel functions at local thunks."""
    buf = bytearray(d)
    syms = symtab_raw(d)
    thunk_idx = {}
    for i, (name, shndx, info) in enumerate(syms):
        if name.startswith('__z8_cfi_jt_') and shndx != 0:
            thunk_idx[name[len('__z8_cfi_jt_'):]] = i
    rewrote = {}
    for sec in elf_sections(buf):
        if sec['type'] != 4 or sec['entsize'] != 24:  # SHT_RELA
            continue
        for i in range(sec['size'] // 24):
            o = sec['off'] + i * 24
            r_off, r_info, r_add = struct.unpack_from('<QQq', buf, o)
            symidx = r_info >> 32
            rtype = r_info & 0xffffffff
            if rtype != 257 or symidx >= len(syms):  # R_AARCH64_ABS64
                continue
            name, shndx, info = syms[symidx]
            if shndx != 0 or name not in thunk_idx:
                continue
            struct.pack_into('<QQq', buf, o, r_off, (thunk_idx[name] << 32) | rtype, 0)
            rewrote[name] = rewrote.get(name, 0) + 1
    return bytes(buf), rewrote


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--crc', required=True)
    ap.add_argument('--vermagic', required=True)
    ap.add_argument('--verify', action='store_true')
    ap.add_argument('--report', action='store_true')
    ap.add_argument('kos', nargs='+')
    a = ap.parse_args()

    baseline = {k: int(v) & 0xffffffff for k, v in json.load(open(a.crc)).items()}
    data = {}
    for p in a.kos:
        data[p] = open(p, 'rb').read()

    # exported CRCs of every built module (module-to-module symbols)
    built_exports = {}
    for p, d in data.items():
        for name, crc in exports_of(d).items():
            built_exports.setdefault(name, {}).setdefault(crc, []).append(os.path.basename(p))
    # if a symbol has conflicting built export CRCs, prefer the module that owns it
    flat_exports = {}
    for name, crcs in built_exports.items():
        flat_exports[name] = sorted(crcs)[0]
        if len(crcs) > 1:
            print(f'WARN export CRC conflict for {name}: {[(hex(k), v) for k, v in crcs.items()]}')

    desired = {}
    for p, d in data.items():
        # module_layout is mandatory even though the loader resolves it specially;
        # keep it so CONFIG_MODVERSIONS' check_modstruct_version passes.
        imports = sorted(set(undefined_of(d)) | {'module_layout'})
        entries = []
        unknown = []
        from_built = []
        for name in imports:
            if name in flat_exports:
                crc = flat_exports[name]
                from_built.append(name)
            elif name in baseline:
                crc = baseline[name]
            else:
                unknown.append(name)
                continue
            entries.append((crc, name))
        entries.sort(key=lambda x: x[1])
        desired[p] = entries
        got = {name: crc for crc, name in read_versions(d)}
        bad = [(n, got.get(n), c) for c, n in entries if got.get(n) != c]
        print(f'{os.path.basename(p)}: imports={len(imports)} entries={len(entries)} '
              f'from_built={len(from_built)} unknown={len(unknown)} '
              f'current_versions={len(got)} would_change={len(bad)}')
        if unknown:
            print(f'  no CRC (left unchecked): {" ".join(unknown)}')
        if a.report:
            for n in from_built:
                print(f'  module-symbol {n} -> {flat_exports[n]:08x}')
            for n, old, new in bad:
                print(f'  fix {n}: {old if old is None else "%08x" % old} -> {new:08x}')
        if a.verify:
            if bad:
                print(f'  VERIFY FAIL: {len(bad)} entries differ')
                return 1
            if read_vermagic(d) != a.vermagic:
                print('  VERIFY FAIL: vermagic mismatch')
                return 1

    if a.verify:
        print('verify OK')
        return 0

    for p, d in data.items():
        out = rewrite_versions(d, desired[p])
        out = patch_modinfo(out, a.vermagic)
        if not a.verify:
            out, rw = redirect_cfi_thunks(out)
            if rw:
                print(f'  cfi thunks {os.path.basename(p)}: {rw}')
        assert read_vermagic(out) == a.vermagic
        got = {name: crc for crc, name in read_versions(out)}
        for crc, name in desired[p]:
            assert got[name] == crc, name
        open(p, 'wb').write(out)
        print(f'wrote {p} ({len(out)} bytes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
