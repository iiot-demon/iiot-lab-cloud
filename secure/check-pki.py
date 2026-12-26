#!/usr/bin/env python3
"""Check only a local workload bundle; no keys or secret values are printed."""
import os
from pathlib import Path
import stat
import subprocess
import sys


def main():
    directory = Path(os.environ["IIOT_PKI_DIR"]).expanduser()
    if not directory.is_absolute() or directory.is_symlink() or stat.S_IMODE(directory.stat().st_mode)&0o077:
        raise ValueError("IIOT_PKI_DIR must be an absolute private directory (0700)")
    resolved=directory.resolve()
    if any((p/".git").exists() for p in (resolved,*resolved.parents)):
        raise ValueError("Keep PKI bundles outside the repository")
    roots=set()
    for service in sys.argv[1:]:
        if service=="simulation-token":
            token=resolved/service
            if token.is_symlink() or not token.is_file() or len(token.read_text().strip())<32:
                raise ValueError("Missing or invalid simulation token")
            continue
        p=resolved/service
        if p.is_symlink() or stat.S_IMODE(p.stat().st_mode)&0o077:
            raise ValueError(f"Unprotected service directory: {p}")
        for f in ("ca.pem","peer-ca.pem","cert.pem","key.pem"):
            entry=p/f
            if entry.is_symlink() or not entry.is_file():
                raise ValueError(f"Missing regular file: {entry}")
        def openssl(*args):
            return subprocess.check_output(["openssl",*map(str,args)],text=True)
        roots.add((p/"ca.pem").read_bytes())
        openssl("verify","-CAfile",p/"ca.pem","-untrusted",p/"peer-ca.pem",p/"cert.pem")
        openssl("x509","-noout","-checkend","86400","-in",p/"cert.pem")
        subject=openssl("x509","-noout","-subject","-nameopt","RFC2253","-in",p/"cert.pem").strip()
        if subject != f"subject=CN={service}":
            raise ValueError(f"Wrong workload certificate: {service}")
        if openssl("x509","-pubkey","-noout","-in",p/"cert.pem") != openssl("pkey","-pubout","-in",p/"key.pem"):
            raise ValueError(f"Key mismatch: {service}")
    if len(roots)!=1:
        raise ValueError("Mixed root CAs in local bundle")
    print("PKI bundle verified; certificates valid for at least 24h")


if __name__=="__main__":
    try: main()
    except (OSError,ValueError,KeyError,subprocess.CalledProcessError) as e:
        print(f"PKI preflight failed: {e}",file=sys.stderr);sys.exit(1)
