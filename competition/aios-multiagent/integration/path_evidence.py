"""Check path claims against scoped observations. Never substitute a root into a model answer."""
import errno
from pathlib import PurePosixPath
import re

DIRECTORY_ERRORS = frozenset({errno.ENOENT, errno.ENOTDIR, errno.EACCES})
_MODE = re.compile(r"^([d-][rwxstST-]{9})\s+(\S+)\s+(\S+)\s+(.+)$")


def path_components(observation):
    """Decode namei without inferring paths through links or unreported components."""
    if "components" in observation:
        return observation["components"]
    path = PurePosixPath(observation["operation_path"])
    lines = observation.get("namei", "").splitlines()
    rows = []
    if not lines or lines[0] != "f: " + str(path):
        return rows
    for step, line in enumerate(lines[1:]):
        if step >= len(path.parts):
            return []
        full = "/" if step == 0 else str(PurePosixPath(*path.parts[:step + 1]))
        match = _MODE.fullmatch(line)
        if match and match[4] == path.parts[step]:
            rows.append({"path": full, "mode": match[1], "owner": match[2], "group": match[3]})
        elif line.strip() == path.parts[step] + " - No such file or directory":
            rows.append({"path": full, "missing": True})
            break
        elif line.strip() == path.parts[step] + " - Not a directory":
            break
        else:
            return []
    return rows


def _permission(component, user, bit):
    if not user or user == "root":
        return None
    mode = component["mode"]
    if component["owner"] == user:
        return mode[bit] not in ("-", "S", "T")
    # When group membership is not established, both classes must agree.
    by_group = mode[bit + 3] not in ("-", "S", "T")
    by_other = mode[bit + 6] not in ("-", "S", "T")
    return by_group if by_group == by_other else None


def requires_components(operation):
    error = operation.get("errno")
    return error in DIRECTORY_ERRORS or (error == errno.EPERM and operation.get("action") == "unlink")


def observed_blocker(error, target, action, path_rows, user):
    if error == errno.EPERM and action == "unlink":
        by_path = {row["path"]: row for row in path_rows}
        parent = by_path.get(str(PurePosixPath(target).parent), {})
        leaf = by_path.get(target, {})
        if (user and user != "root" and parent.get("mode", "").endswith(("t", "T"))
                and "owner" in leaf and user not in (parent.get("owner"), leaf["owner"])):
            return target
        return None
    for component in path_rows:
        path = component["path"]
        leaf = path == target
        if component.get("missing"):
            return path if error == errno.ENOENT else None
        mode = component["mode"]
        if not leaf and not mode.startswith("d"):
            return path if error == errno.ENOTDIR else None
        if error == errno.EACCES:
            if leaf and action != "read":
                return None
            allowed = _permission(component, user, 1 if leaf else 3)
            if allowed is None:
                return None
            if not allowed:
                return path
    return None


def path_chain(candidates, operations, metadata, user, status_ref, operation_ref, path_ref,
               readonly_mounts=None, mount_evidence_ref="A1"):
    """Return per-claim evidence only if every recorded failure has a matching claim."""
    failures = [op for op in operations if "errno" in op]
    chain = []
    verified = set()
    for op in failures:
        for target in op["paths"]:
            component_rows = metadata.get(target, [])
            mount_ref = None
            if op["errno"] == errno.EROFS:
                object_path = (readonly_mounts or {}).get(target)
                if not object_path:
                    continue
                mount_ref = mount_evidence_ref
            else:
                object_path = (observed_blocker(op["errno"], target, op["action"], component_rows, user)
                               if requires_components(op) else target)
            key = (object_path, op["errno"])
            if not any((row["path"], row["errno"]) == key
                       and (mount_ref is None or row.get("evidence_ref") == mount_ref)
                       for row in candidates):
                continue
            verified.add(key)
            chain.append({"path": object_path, "operation_path": target, "errno": op["errno"],
                          "status_ref": status_ref, "operation_ref": operation_ref,
                          **({"path_ref": path_ref} if component_rows and not mount_ref else {}),
                          **({"mount_ref": mount_ref} if mount_ref else {})})
            break
        else:
            return []
    return chain if verified == {(row["path"], row["errno"]) for row in candidates} else []
