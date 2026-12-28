"""最小 AVB vbmeta 解析器（只读）：取出 HASH descriptor 的 image_size / salt / digest。

描述符真实布局（AVB 规范，大端，全部 8 字节对齐）：
    AvbDescriptor       { u64 tag; u64 num_bytes_following; }
    PROPERTY(0)         { u64 key_len; u64 value_len; key; value; }
    HASHTREE(1)         { u32 dm_verity_version; u64 image_size; u64 tree_offset; u64 tree_size;
                          u32 data_block_size; u32 hash_block_size; u32 fec_num_roots;
                          u64 fec_offset; u64 fec_size; u8 hash_alg[32];
                          u32 partition_name_len; u32 salt_len;
                          name; root_digest; salt; }
    HASH(2)             { u64 image_size; u8 hash_alg[32]; u32 partition_name_len;
                          u32 salt_len; u32 digest_len; u8 flags;
                          name; salt; digest; }
    KERNEL_CMDLINE(3)   { u32 flags; u32 cmdline_len; cmdline; }
    CHAIN_PARTITION(4)  { u32 rollback_index_location; u32 name_len; u32 pk_len;
                          name; public_key; }

用法:
    python tools/avb_parse.py <vbmeta.bin> [--match 镜像...]
"""
import hashlib
import struct
import sys

TAGS = {0: "PROPERTY", 1: "HASHTREE", 2: "HASH", 3: "KERNEL_CMDLINE",
        4: "CHAIN_PARTITION", 5: "FINGERPRINT"}


def u64(d, o): return struct.unpack_from(">Q", d, o)[0]
def u32(d, o): return struct.unpack_from(">I", d, o)[0]


def parse(data):
    assert data[:4] == b"AVB0", "不是 AVB0 vbmeta"
    auth, aux, algo = u64(data, 12), u64(data, 20), u32(data, 28)
    doff, dsz = u64(data, 96), u64(data, 104)
    # hash/signature 在 auth 块内；public_key/descriptors 在 aux 块内，
    # 所以 descriptors 的绝对位置 = 256 + auth + descriptors_offset（不含 aux！）
    start = 256 + auth + doff
    descs, p, end = [], start, start + dsz
    while p + 16 <= end:
        tag, nbf = u64(data, p), u64(data, p + 16 - 8)
        nbf = u64(data, p + 8)
        if tag not in TAGS:
            break
        b = p + 16
        info = {"kind": TAGS[tag]}
        if tag == 0:
            kl, vl = u64(data, b), u64(data, b + 8)
            info["key"] = data[b + 16:b + 16 + kl].decode(errors="replace")
            info["value"] = data[b + 16 + kl:b + 16 + kl + vl].decode(errors="replace")
        elif tag == 1:
            info["image_size"] = u64(data, b + 4)
            info["tree_offset"] = u64(data, b + 12)
            info["data_block_size"] = u32(data, b + 36)
            info["hash_block_size"] = u32(data, b + 40)
            alg = data[b + 60:b + 92].split(b"\x00")[0].decode(errors="replace")
            nl, sl = u32(data, b + 92), u32(data, b + 96)
            info["name"] = data[b + 100:b + 100 + nl].decode(errors="replace")
            off = b + 100 + nl
            info["digest_len"] = sl - sl  # placeholder
            info["alg"] = alg
            info["name_len"] = nl
            info["salt_len"] = sl
        elif tag == 2:
            info["image_size"] = u64(data, b)
            info["alg"] = data[b + 8:b + 40].split(b"\x00")[0].decode(errors="replace")
            nl, sl, dl = u32(data, b + 40), u32(data, b + 44), u32(data, b + 48)
            flags = data[b + 52]
            off = b + 53
            info["name"] = data[off:off + nl].decode(errors="replace"); off += nl
            info["salt"] = data[off:off + sl]; off += sl
            info["digest"] = data[off:off + dl]
            info["digest_len"] = dl
            info["flags"] = flags
        elif tag == 3:
            cl = u32(data, b + 4)
            info["cmdline"] = data[b + 8:b + 8 + cl].decode(errors="replace")
        elif tag == 4:
            info["rollback_index_location"] = u32(data, b)
            nl, pl = u32(data, b + 4), u32(data, b + 8)
            info["name"] = data[b + 12:b + 12 + nl].decode(errors="replace")
            info["pk_len"] = pl
        descs.append(info)
        p += 16 + nbf
        p = (p + 7) // 8 * 8
    return {"auth": auth, "aux": aux, "algo": algo, "desc_start": start,
            "desc_size": dsz, "descs": descs}


def main():
    data = open(sys.argv[1], "rb").read()
    r = parse(data)
    print(f"auth={r['auth']} aux={r['aux']} algo={r['algo']} "
          f"descriptors @0x{r['desc_start']:X} size={r['desc_size']}")
    for d in r["descs"]:
        k = d["kind"]
        if k == "HASH":
            print(f"  [HASH] {d['name']}: image_size={d['image_size']} (0x{d['image_size']:X}) "
                  f"alg={d['alg']} salt={d['salt'].hex()} digest={d['digest'].hex()}")
        elif k == "HASHTREE":
            print(f"  [HASHTREE] {d['name']}: image_size={d['image_size']} "
                  f"data_blk={d['data_block_size']} hash_blk={d['hash_block_size']} alg={d['alg']}")
        elif k == "CHAIN":
            pass
        elif k == "CHAIN_PARTITION":
            print(f"  [CHAIN] {d['name']}: rollback_loc={d['rollback_index_location']} pk={d['pk_len']}B")
        elif k == "PROPERTY":
            print(f"  [PROPERTY] {d['key']}={d['value']}")
        elif k == "KERNEL_CMDLINE":
            print(f"  [CMDLINE] {d['cmdline']}")

    if "--match" in sys.argv:
        cands = sys.argv[sys.argv.index("--match") + 1:]
        hashes = [d for d in r["descs"] if d["kind"] == "HASH"]
        for cand in cands:
            cd = open(cand, "rb").read()
            print(f"\n候选 {cand}  文件 {len(cd)} 字节")
            for d in hashes:
                n = d["image_size"]
                if len(cd) < n:
                    print(f"  {d['name']}: 文件不足 {n} 字节")
                    continue
                got = hashlib.sha256(cd[:n]).hexdigest()
                print(f"  {d['name']}: 前 {n} 字节 sha256={got}")
                print(f"      期望={d['digest'].hex()}  {'✅ 匹配' if got == d['digest'].hex() else '❌ 不匹配'}")


if __name__ == "__main__":
    main()
