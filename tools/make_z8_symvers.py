#!/usr/bin/env python3
"""Write a Module.symvers for modpost from the Z8 stock-module CRC baseline.

Every symbol is attributed to vmlinux; only the CRC matters to modpost, which
uses it to fill the module's __versions.  8 symbols absent from the baseline
are not written (retarget_z8_ko.py leaves them unchecked, same as before).
"""
import json
import sys


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else 'data/z8-crc-baseline.json'
    dst = sys.argv[2] if len(sys.argv) > 2 else 'out/Module.symvers'
    base = json.load(open(src))
    with open(dst, 'w', newline='\n') as f:
        for name in sorted(base):
            f.write("0x%08x\t%s\tvmlinux\tEXPORT_SYMBOL\t\n" % (int(base[name]) & 0xffffffff, name))
    print('wrote %s: %d symbols' % (dst, len(base)))


if __name__ == '__main__':
    main()
