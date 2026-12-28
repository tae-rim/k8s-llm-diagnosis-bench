"""Deterministic replay of read-only kubectl commands from a captured snapshot."""
import re
import shlex
from pathlib import Path

ALIAS = {
    "po": "pod", "pod": "pod", "pods": "pod",
    "deploy": "deployment", "deployment": "deployment", "deployments": "deployment",
    "rs": "replicaset", "replicaset": "replicaset", "replicasets": "replicaset",
    "sts": "statefulset", "statefulset": "statefulset", "statefulsets": "statefulset",
    "svc": "service", "service": "service", "services": "service",
    "pvc": "persistentvolumeclaim", "persistentvolumeclaim": "persistentvolumeclaim",
    "persistentvolumeclaims": "persistentvolumeclaim",
    "job": "job", "jobs": "job", "no": "node", "node": "node", "nodes": "node",
    "sc": "storageclass", "storageclass": "storageclass", "storageclasses": "storageclass",
    "ev": "events", "event": "events", "events": "events",
    "ep": "endpoints", "endpoints": "endpoints", "endpointslices": "endpoints",
    "cm": "configmaps", "configmap": "configmaps", "configmaps": "configmaps",
    "secret": "secrets", "secrets": "secrets", "all": "all",
    "lws": "leaderworkerset", "leaderworkerset": "leaderworkerset", "leaderworkersets": "leaderworkerset",
}
# kind name used by `kubectl get -o name` (and therefore in snapshot file names)
OBJ = {"pod": "pod", "deployment": "deployment.apps", "replicaset": "replicaset.apps",
       "statefulset": "statefulset.apps", "service": "service", "job": "job.batch",
       "persistentvolumeclaim": "persistentvolumeclaim", "node": "node",
       "leaderworkerset": "leaderworkerset.leaderworkerset.x-k8s.io"}
LIST = {"pod": "get pods -o wide", "events": "get events", "persistentvolumeclaim": "get pvc",
        "service": "get svc", "endpoints": "get endpoints", "configmaps": "get configmaps",
        "secrets": "get secrets", "node": "get nodes -o wide", "storageclass": "get storageclass",
        "all": "get all"}
MAXCH = 16000
UNSUPPORTED = "error: unsupported command (read-only snapshot: get, describe, logs only)"


class Snapshot:
    def __init__(self, d):
        self.files = {p.name[:-4]: p for p in Path(d).glob("*.txt")}

    def _read(self, key, tail=False):
        p = self.files.get(key.replace(" ", "_").replace("/", "_"))
        if p is None:
            return None
        txt = p.read_text(errors="replace").split("\n", 1)[-1]  # drop the "$ kubectl" header
        if len(txt) > MAXCH and not getattr(self, "_raw", False):
            txt = ("...[truncated]...\n" + txt[-MAXCH:]) if tail else (txt[:MAXCH] + "\n...[truncated]...")
        return txt

    def _objects(self, kind):
        pre = f"describe_{OBJ[kind]}_"
        return sorted(k[len(pre):] for k in self.files if k.startswith(pre))

    def _resolve(self, kind, name):
        objs = self._objects(kind)
        if name in objs:
            return name
        cands = [o for o in objs if o.startswith(name)]
        return cands[0] if len(cands) == 1 else None

    def run(self, cmd):
        """Run `kubectl ...` optionally followed by `| grep/tail/head` filters."""
        parts = [p.strip() for p in cmd.split("|")]
        out = self._run(parts[0], raw=len(parts) > 1)
        for f in parts[1:]:
            out = _filter(out, f)
        if len(out) > MAXCH:
            out = "...[truncated]...\n" + out[-MAXCH:]
        return out

    def _run(self, cmd, raw=False):
        self._raw = raw
        try:
            a = shlex.split(cmd.strip())
        except ValueError:
            return UNSUPPORTED
        if a and a[0] == "kubectl":
            a = a[1:]
        # strip namespace / global flags
        out, i, ns = [], 0, "llm"
        while i < len(a):
            if a[i] in ("-n", "--namespace"):
                ns = a[i + 1] if i + 1 < len(a) else ns
                i += 2; continue
            if a[i] == "--context":
                i += 2; continue
            if a[i].startswith(("--namespace=", "-n=", "--context=")) or a[i] in ("-A", "--all-namespaces"):
                i += 1; continue
            out.append(a[i]); i += 1
        a = out
        if not a:
            return UNSUPPORTED
        verb, rest = a[0], a[1:]
        if verb == "logs":
            return self._logs(rest)
        if verb not in ("get", "describe"):
            return UNSUPPORTED
        fmt = None
        pos = []
        j = 0
        while j < len(rest):
            t = rest[j]
            if t in ("-o", "--output"):
                fmt = rest[j + 1] if j + 1 < len(rest) else None; j += 2; continue
            if t.startswith(("-o", "--output=")):
                fmt = t.split("=", 1)[-1] if "=" in t else t[2:]; j += 1; continue
            if t.startswith("-"):
                j += 1; continue
            pos.append(t); j += 1
        if not pos:
            return UNSUPPORTED
        targets = []
        for p in pos[0].split(","):
            if "/" in p:
                k, n = p.split("/", 1)
                targets.append((ALIAS.get(k.lower()), n))
            else:
                targets.append((ALIAS.get(p.lower()), None))
        if len(pos) > 1 and len(targets) == 1:
            targets = [(targets[0][0], n) for n in pos[1:]]
        if ns != "llm" and verb == "get" and targets[0] == ("pod", None):
            return self._read(f"get pods -o wide -n {ns}") or f"No resources found in {ns} namespace."
        res = []
        for kind, name in targets:
            if kind is None:
                res.append(f"error: the server doesn't have a resource type \"{pos[0]}\""); continue
            res.append(self._getdesc(verb, kind, name, fmt) or "No resources found in llm namespace.")
        return "\n".join(res)

    def _getdesc(self, verb, kind, name, fmt):
        if kind in ("events", "endpoints", "configmaps", "secrets", "all", "storageclass") or kind not in OBJ:
            if kind == "storageclass" and fmt in ("yaml", "json"):
                return self._read("get storageclass -o yaml") or "No resources found."
            if verb == "describe" and kind not in OBJ:
                return self._read(LIST.get(kind, "")) or "No resources found in llm namespace."
            return self._read(LIST.get(kind, "")) or "No resources found in llm namespace."
        if name is None:
            if verb == "get" and fmt not in ("yaml", "json"):
                if kind in LIST:
                    return self._read(LIST[kind])
                rows = [l for l in (self._read("get all") or "").splitlines()
                        if l.startswith(OBJ[kind].split(".")[0] + ".") or l.startswith(kind + "/")]
                return "\n".join(rows) or "No resources found in llm namespace."
            objs = self._objects(kind)
            if not objs:
                return "No resources found in llm namespace."
            key = (lambda o: f"get {OBJ[kind]}/{o} -o yaml") if verb == "get" else (lambda o: f"describe {OBJ[kind]}/{o}")
            return "\n---\n".join(self._read(key(o)) or "" for o in objs)
        full = self._resolve(kind, name)
        if full is None:
            return f'Error from server (NotFound): {kind}s "{name}" not found'
        if verb == "describe":
            return self._read(f"describe {OBJ[kind]}/{full}")
        if fmt in ("yaml", "json"):
            return self._read(f"get {OBJ[kind]}/{full} -o yaml")
        lst = self._read(LIST.get(kind, "get all")) or ""
        rows = lst.splitlines()
        return "\n".join(rows[:1] + [r for r in rows if full in r])

    def _logs(self, rest):
        prev = any(t in ("-p", "--previous", "--previous=true") for t in rest)
        cont, pos, j = None, [], 0
        while j < len(rest):
            t = rest[j]
            if t in ("-c", "--container"):
                cont = rest[j + 1] if j + 1 < len(rest) else None; j += 2; continue
            if t.startswith("--container="):
                cont = t.split("=", 1)[1]; j += 1; continue
            if t in ("--tail", "--since", "--since-time"):
                j += 2; continue
            if t.startswith("-"):
                j += 1; continue
            pos.append(t); j += 1
        if not pos:
            return UNSUPPORTED
        target = pos[0]
        if "/" in target:
            k, n = target.split("/", 1)
            k = ALIAS.get(k.lower(), k)
            if k == "pod":
                target = n
            else:  # deploy/job/... -> newest matching pod (kubectl picks one pod)
                pods = [p for p in self._objects("pod") if p.startswith(n + "-")]
                if not pods:
                    return f'error: no pods found for {k} "{n}"'
                target = pods[-1]
        full = self._resolve("pod", target)
        if full is None:
            return f'Error from server (NotFound): pods "{target}" not found'
        conts = sorted({m.group(1) for k in self.files
                        for m in [re.match(rf"logs_pod_{re.escape(full)}_-c_([^_]+)", k)] if m})
        if cont is None:
            if len(conts) > 1:
                return (f"error: a container name must be specified for pod {full}, "
                        f"choose one of: [{' '.join(conts)}]")
            cont = conts[0] if conts else None
        key = f"logs pod/{full} -c {cont}" + (" --previous" if prev else "")
        out = self._read(key, tail=True)
        return out if out is not None else f"error: container {cont} not found in pod {full}"


def _filter(text, f):
    try:
        a = shlex.split(f)
    except ValueError:
        return "error: unsupported pipe"
    if not a:
        return text
    lines = text.splitlines()
    if a[0] in ("grep", "egrep"):
        flags = [x for x in a[1:] if x.startswith("-")]
        pats = [x for x in a[1:] if not x.startswith("-")]
        if not pats:
            return "error: grep needs a pattern"
        fl = re.I if any("i" in x for x in flags) else 0
        inv = any("v" in x for x in flags)
        ctx = 0
        for x in flags:
            m = re.match(r"-[AB C]?(\d+)$", x) or re.match(r"-[ABC](\d+)$", x)
            if m: ctx = int(m.group(1))
        try:
            rx = re.compile(pats[0], fl)
        except re.error:
            rx = re.compile(re.escape(pats[0]), fl)
        hit = [i for i, l in enumerate(lines) if bool(rx.search(l)) != inv]
        keep = sorted({j for i in hit for j in range(max(0, i - ctx), min(len(lines), i + ctx + 1))})
        return "\n".join(lines[j] for j in keep)
    if a[0] in ("tail", "head"):
        n = 10
        for i, x in enumerate(a[1:], 1):
            if x == "-n" and i + 1 < len(a):
                if not re.fullmatch(r"[+-]?\d+", a[i + 1]):  # malformed count: report it, as a shell would, instead of crashing
                    return f"{a[0]}: illegal line count -- {a[i + 1]}"
                n = int(a[i + 1])
            elif re.match(r"-n?\d+$", x): n = int(x.lstrip("-n"))
        return "\n".join(lines[-n:] if a[0] == "tail" else lines[:n])
    if a[0] == "wc" and "-l" in a:
        return str(len(lines))
    return f"error: unsupported pipe command '{a[0]}' (supported: grep, tail, head, wc -l)"
