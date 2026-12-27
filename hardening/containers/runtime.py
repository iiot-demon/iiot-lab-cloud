#!/usr/bin/env python3
"""Stage per-service credentials and check secure Compose runtime. Never print secrets."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True)


def memory_bytes(value):
    match = re.fullmatch(r"(\d+)([kmgt])?b?", str(value).lower())
    require(match, "Invalid memory limit")
    return int(match[1]) * 1024 ** (" kmgt".index(match[2] or " "))


def policy(config, bundle):
    """Use resolved Compose config, with only explicit PKI-file mounts."""
    services = config["services"]
    result = {}
    seen = set()
    for name, service in services.items():
        uid, gid = map(int, str(service["user"]).split(":"))
        require(uid > 0 and uid == gid and uid not in seen, f"{name}: distinct non-root UID required")
        seen.add(uid)
        require(service.get("read_only") and set(service.get("cap_drop", [])) == {"ALL"}
                and not service.get("cap_add") and not service.get("privileged"),
                f"{name}: unsafe Compose permissions")
        require(service.get("security_opt") == ["no-new-privileges:true"], f"{name}: security options differ")
        require(not service.get("devices") and service.get("pid") != "host"
                and service.get("network_mode") != "host", f"{name}: unsafe host access")
        mounts = []
        binds = {}
        for mount in service.get("volumes", []):
            target = mount["target"]
            if mount["type"] == "bind":
                binds[target] = mount["source"]
            broker_identity = name == "cloud-broker" and target in {
                "/etc/mosquitto/certs/" + cert for cert in ("ca.pem", "peer-ca.pem", "cert.pem", "key.pem")
            }
            if not (target.startswith("/run/iiot-pki/") or broker_identity):
                require(mount["type"] == "volume" or
                        (mount["type"] == "bind" and mount.get("read_only")),
                        f"{name}: unexpected writable bind")
                require(not target.endswith("docker.sock"), f"{name}: Docker socket forbidden")
                continue
            require(mount["type"] == "bind" and mount.get("read_only"), f"{name}: writable key mount")
            rel = Path(mount["source"]).relative_to(Path(bundle) / ".container-runtime")
            require(len(rel.parts) in (2, 3) and rel.parts[0] == name
                    and all(re.fullmatch(r"[a-z0-9][a-z0-9.-]*", p) and p not in (".", "..") for p in rel.parts),
                    f"{name}: invalid staged credential path")
            require(rel.parts[-1] in ("key.pem", "cert.pem", "ca.pem", "peer-ca.pem", "simulation-token"),
                    f"{name}: unexpected credential")
            mounts.append({"path": str(rel), "target": target})
        require(mounts, f"{name}: missing credentials")
        result[name] = dict(uid=uid, mounts=mounts, binds=binds, memory=memory_bytes(service["mem_limit"]),
                            cpus=float(service["cpus"]), pids=int(service["pids_limit"]))
    return {"project": config["name"], "services": result}


def regular(path):
    s = path.lstat()
    require(stat.S_ISREG(s.st_mode), "Credential is not a regular file")
    return s


def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    s = path.lstat()
    require(stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and stat.S_IMODE(s.st_mode) == 0o700,
            "Staging directory is not private or owned by the daemon namespace root")


def stage(plan, source, dest):
    """Run as root inside a short-lived networkless container, also rootless-safe."""
    require(os.geteuid() == 0, "Stage helper requires daemon namespace root")
    os.umask(0o077)
    require(stat.S_ISDIR(dest.lstat().st_mode) and stat.S_IMODE(dest.stat().st_mode) == 0o700,
            "Staging root must be private")
    changed = False
    generation = hashlib.sha256()
    for name, service in plan["services"].items():
        private_dir(dest / name)
        for mount in service["mounts"]:
            rel = Path(mount["path"])
            require(rel.parts[0] == name and len(rel.parts) in (2, 3)
                    and all(p not in (".", "..") for p in rel.parts), "Invalid staged path")
            src = source.joinpath(*rel.parts[1:])
            if len(rel.parts) == 3:
                s = src.parent.lstat()
                require(stat.S_ISDIR(s.st_mode) and not stat.S_IMODE(s.st_mode) & 0o077,
                        "Source directory must be protected")
                private_dir(dest / name / rel.parts[1])
            regular(src)
            data = src.read_bytes()
            generation.update(str(rel).encode() + b"\0" + hashlib.sha256(data).digest())
            target = dest / rel
            uid = service["uid"]
            if target.exists() or target.is_symlink():
                s = regular(target)
                if (s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)) == (uid, uid, 0o400) and target.read_bytes() == data:
                    continue
            # Replacing a bind-mounted inode requires Compose recreation.
            fd, tmp = tempfile.mkstemp(dir=target.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fchmod(stream.fileno(), 0o400)
                    os.fchown(stream.fileno(), uid, uid)
                os.replace(tmp, target)
            finally:
                Path(tmp).unlink(missing_ok=True)
            changed = True
    print(json.dumps({"changed": changed, "generation": generation.hexdigest()}))


def containers(project):
    ids = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={project}").split()
    if not ids:
        return {}
    found = {}
    for c in json.loads(docker("inspect", *ids)):
        labels = c["Config"]["Labels"]
        if labels.get("com.docker.compose.oneoff", "").lower() == "true":
            continue
        service = labels.get("com.docker.compose.service")
        require(service not in found, f"{service}: duplicate containers")
        found[service] = c
    return found


def config_checks(name, c, expected, apparmor, rootless):
    h, state = c["HostConfig"], c["State"]
    user = str(expected["uid"])
    require(c["Config"]["User"] == user + ":" + user, f"{name}: wrong user")
    require(h["ReadonlyRootfs"] and not h["Privileged"] and
            {x.upper().removeprefix("CAP_") for x in h.get("CapDrop") or []} == {"ALL"}
            and not h.get("CapAdd"), f"{name}: unsafe capabilities/rootfs")
    require(h.get("SecurityOpt") in (["no-new-privileges"], ["no-new-privileges:true"]),
            f"{name}: unexpected security options")
    if apparmor:
        require(c.get("AppArmorProfile") == "docker-default", f"{name}: default AppArmor not applied")
    require((rootless or h["Memory"] == expected["memory"] and
            h["NanoCpus"] == int(expected["cpus"] * 1e9) and h["PidsLimit"] == expected["pids"]),
            f"{name}: resource limit configuration differs")
    require(not h.get("Devices") and h["NetworkMode"] != "host" and h["PidMode"] != "host",
            f"{name}: unsafe host access")
    require(h["LogConfig"]["Type"] == "json-file" and
            h["LogConfig"]["Config"].get("max-size") == "5m" and
            h["LogConfig"]["Config"].get("max-file") == "3", f"{name}: log bounds missing")
    mounts = {m["Destination"]: m for m in c["Mounts"]}
    actual_binds = {m["Destination"]: m["Source"] for m in c["Mounts"] if m["Type"] == "bind"}
    require(actual_binds == expected["binds"], f"{name}: bind inventory differs")
    for m in expected["mounts"]:
        actual = mounts.get(m["target"], {})
        require(actual and not actual["RW"] and actual["Type"] == "bind"
                and actual["Source"].endswith("/.container-runtime/" + m["path"]),
                f"{name}: unexpected credential mount")
    require(not any(m["Type"] == "bind" and m["RW"] or m["Destination"].endswith("docker.sock")
                    for m in c["Mounts"]), f"{name}: unsafe bind mount")
    require(state["Running"] and not state["OOMKilled"] and not state["Restarting"]
            and state.get("Health", {}).get("Status") != "unhealthy",
            f"{name}: stopped, restarting, unhealthy, or OOM killed")


def engine():
    info = json.loads(docker("info", "--format", "{{json .}}"))
    sec = info["SecurityOptions"]
    require(any("name=seccomp" in opt for opt in sec), "Docker seccomp support required")
    rootless = any("name=rootless" in opt for opt in sec)
    if not rootless:
        require(str(info["CgroupVersion"]) == "2" and all(info.get(k) for k in
                ("MemoryLimit", "PidsLimit")) and (info.get("CpuCfsQuota") or info.get("CPUCfsQuota")),
                "Docker needs cgroup v2 memory, pids and CPU quota support. Inspect docker info; kernel changes are manual.")
    return sec


def check(plan, live=True):
    sec = engine()
    apparmor = any("name=apparmor" in opt for opt in sec)
    rootless = any("name=rootless" in opt for opt in sec)
    require(any("name=seccomp" in opt for opt in sec), "Docker seccomp support required")
    if not apparmor and live:
        print("NOTICE: AppArmor unavailable in this Docker daemon; seccomp remains required")
    found = containers(plan["project"])
    require(set(found) == set(plan["services"]), "Expected service inventory differs")
    for name, expected in plan["services"].items():
        c = found[name]
        config_checks(name, c, expected, apparmor, rootless)
        if live:
            args = ["sh", "-ec", '''
                [ "$(id -u)" = "$1" ] && [ "$(id -g)" = "$1" ]
                shift
                [ ! -w / ]
                grep -Eq '^CapEff:[[:space:]]+0+$' /proc/1/status
                grep -Eq '^CapPrm:[[:space:]]+0+$' /proc/1/status
                grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/1/status
                grep -Eq '^Seccomp:[[:space:]]+2$' /proc/1/status
                for file do
                    [ -r "$file" ] && [ ! -w "$file" ] &&
                      [ "$(stat -c '%u:%a' "$file")" = "$(id -u):400" ] || exit 1
                done
                ''', "check", str(expected["uid"]), *[m["target"] for m in expected["mounts"]]]
            docker("exec", c["Id"], *args)
            # Live cgroup v2 enforcement, when controllers are delegated.
            values = docker("exec", c["Id"], "sh", "-c",
                            "for f in memory.max pids.max cpu.max; do cat /sys/fs/cgroup/$f 2>/dev/null || echo missing; done").splitlines()
            cpu = values[2].split() if len(values) == 3 else []
            good = [len(values)==3 and values[0]==str(expected["memory"]),
                    len(values)==3 and values[1]==str(expected["pids"]),
                    len(cpu)==2 and cpu[0].isdigit() and cpu[1].isdigit() and
                    int(cpu[0]) / int(cpu[1]) == expected["cpus"]]
            if not all(good):
                if not rootless:
                    raise ValueError(f"{name}: cgroup v2 limits not enforced: {values}")
                print(f"NOTICE: {name}: rootless daemon lacks one or more delegated cgroup limits")
            print(f"PASS {name}: UID {expected['uid']}, read-only rootfs, capabilities, seccomp, private files")


def main():
    mode = sys.argv[1]
    if mode == "plan":
        print(json.dumps(policy(json.load(sys.stdin), sys.argv[2])))
    elif mode == "stage":
        stage(json.load(sys.stdin), Path("/source"), Path("/stage"))
    elif mode == "engine":
        engine()
    elif mode == "verify":
        check(json.load(sys.stdin))
    elif mode == "monitor":
        check(json.loads(Path(sys.argv[2]).read_text()), live=False)
    else:
        raise ValueError("Invalid runtime helper operation")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, IndexError) as e:
        # Docker errors may contain command arguments, but never dump Compose JSON.
        print(f"IIOT_CONTAINER_POLICY: {e}", file=sys.stderr)
        sys.exit(1)
