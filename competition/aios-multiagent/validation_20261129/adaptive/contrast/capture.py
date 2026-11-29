"""Capture fresh controlled Linux service cases in the isolated Kylin guest."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess

OLD = Path(__file__).resolve().parents[2] / "kylin-live/paper_guest_cases.py"
FAMILIES = ("chmod_owner", "readlink_regular", "stale_socket", "rmdir_link",
            "owner_and_readlink", "readlink_and_directory", "healthy_observed", "healthy_neighbor_error")
VARIANTS = 2
EXTENSION = r'''
import pwd

FAMILIES = ("chmod_owner", "readlink_regular", "stale_socket", "rmdir_link",
            "owner_and_readlink", "readlink_and_directory", "healthy_observed", "healthy_neighbor_error")
VARIANTS = 2
OriginalScenario = Scenario
PROBE = PROBE.replace('        elif action == "bind":', """
        elif action == "chmod":
            os.chmod(paths[0], 0o644)
        elif action == "readlink":
            os.readlink(paths[0])
        elif action == "connect":
            with socket.socket(socket.AF_UNIX) as sock:
                sock.connect(paths[0])
        elif action == "bind":
""")

class Scenario(OriginalScenario):
    def chmod_owner(self):
        path = self.root / ("lease.dat" if self.variant else "state.dat")
        path.write_text("test\n")
        user = pwd.getpwnam(USER)
        self.add("chmod", path)
        self.fault(errno.EPERM, path, lambda: os.chown(path, 0, 0),
                   lambda: os.chown(path, user.pw_uid, user.pw_gid))

    def readlink_regular(self):
        path = self.root / ("stable" if self.variant else "current")
        target = self.root / "release-file"
        target.write_text("ready\n")
        self.add("readlink", path)
        def on():
            path.unlink(missing_ok=True)
            path.write_text("test\n")
        def off():
            path.unlink()
            path.symlink_to(target.name)
        self.fault(errno.EINVAL, path, on, off)

    def stale_socket(self):
        path = self.root / "backend.sock"
        self.add("connect", path)
        def on():
            with socket.socket(socket.AF_UNIX) as sock:
                sock.bind(str(path))
            path.chmod(0o777)
        def off():
            path.unlink()
            self.listener = socket.socket(socket.AF_UNIX)
            self.listener.bind(str(path))
            self.listener.listen(1)
            path.chmod(0o777)
        self.fault(errno.ECONNREFUSED, path, on, off)

    def rmdir_link(self):
        path = self.root / ("retired" if self.variant else "obsolete")
        target = self.root / "spare"
        target.mkdir()
        self.add("rmdir", path)
        def on():
            path.symlink_to(target.name)
        def off():
            path.unlink()
            path.mkdir()
        self.fault(errno.ENOTDIR, path, on, off)

    def directory_read(self):
        path = self.root / "profile.conf"
        self.add("read", path)
        def on():
            path.unlink(missing_ok=True)
            path.mkdir()
        def off():
            path.rmdir()
            path.write_text("test\n")
        self.fault(errno.EISDIR, path, on, off)

    def healthy(self):
        payload = self.root / "payload.dat"
        payload.write_text("ready\n")
        link = self.root / "activated"
        link.symlink_to(payload.name)
        operations = [("readlink", link), ("read", payload)]
        for action, path in reversed(operations) if self.variant else operations:
            self.add(action, path)

    def arrange(self, family):
        pairs = {"owner_and_readlink": (self.chmod_owner, self.readlink_regular),
                 "readlink_and_directory": (self.readlink_regular, self.directory_read)}
        if family in pairs:
            pair = pairs[family]
            for method in reversed(pair) if self.variant else pair:
                method()
        else:
            super().arrange(family)
'''


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    args = parser.parse_args()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    guest = OLD.read_text(encoding="utf-8").rsplit('if __name__ == "__main__":', 1)[0]
    guest = guest.replace("{group}:{variant}:2026", "{group}:{variant}:adaptive-v1")
    guest = (guest + EXTENSION + "\nmain()\n").encode()
    args.out.mkdir()
    write(args.out / "capture.json", {"commit": head, "guest_sha256": digest(guest)})
    child = subprocess.run(
        ["ssh.exe", "-p", "10023", "-i", str(args.key), "-o", "BatchMode=yes",
         "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes", "root@127.0.0.1", "/usr/bin/python3", "-"],
        input=guest, capture_output=True, timeout=540,
    )
    (args.out / "capture.stderr.txt").write_bytes(child.stderr.replace(b"\r\n", b"\n"))
    if child.returncode:
        (args.out / "capture.partial.txt").write_bytes(child.stdout)
        child.check_returncode()
    data = json.loads(child.stdout)
    counts = Counter(row["group"] for row in data["truth"].values())
    if counts != {key: VARIANTS for key in FAMILIES} or not data["inputs"].keys() == data["truth"].keys() == data["interventions"].keys():
        raise ValueError("capture did not cover the preregistered families")
    for field in ("inputs", "truth", "interventions"):
        write(args.out / f"{field}.json", data[field])
    write(args.out / "manifest.json", {"capture": head, "platform": data["platform"],
          "families": counts, "cases": len(data["inputs"]),
          **{field + "_sha256": digest((args.out / f"{field}.json").read_bytes())
             for field in ("inputs", "truth", "interventions")}})
    print(f"Frozen {len(data['inputs'])} cases; each repair verified.")


if __name__ == "__main__":
    main()
