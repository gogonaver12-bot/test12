"""다른 세션·저장소 작업 찾아서 가져오기: Claude 세션들이 깃허브 브랜치에 올린 스킬·프롬프트·팀원·기능 중
이 앱에 없는 것을 보여주고, 골라서 가져온다 (키·.env·data·워크플로는 차단)."""
import re
import subprocess

from . import store

WANT = ("skills/", "prompts/", "agents/", "plugins/")
BLOCK = re.compile(r"(^|/)(\.env|\.github/|data/)|secret|token|credential|password|\.pem$|\.key$", re.I)


def _git(*a, cwd=None, timeout=120, text=True):
    r = subprocess.run(["git", *a], cwd=cwd or store.ROOT, capture_output=True, text=text, timeout=timeout)
    return r.stdout if r.returncode == 0 else ("" if text else b"")


def sources():
    """config.yaml → sources (이름: 깃 주소). 'self' 는 이 저장소의 다른 브랜치."""
    return {"self": None, **(store.cfg().get("sources") or {})}


def _repo(name):
    if name == "self" or not sources().get(name):
        _git("fetch", "origin", "--quiet", "--prune")
        return store.ROOT, "origin/"
    d = store.DATA / "sources" / re.sub(r"[^\w-]", "_", name)
    if not (d / "HEAD").exists():
        d.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--bare", "--filter=blob:none", "--quiet", sources()[name], str(d), timeout=300)
    else:
        _git("fetch", "--quiet", "--prune", "origin", "+refs/heads/*:refs/heads/*", cwd=d, timeout=300)
    return d, ""


def _local_sha(path):
    f = store.ROOT / path
    return _git("hash-object", str(f)).strip() if f.exists() else ""


def scan(only=None, limit=15):
    out = []
    for name in ([only] if only else sources()):
        try:
            repo, pre = _repo(name)
        except Exception as e:
            out.append(f"- {name}: 못 읽음 ({str(e)[:60]})")
            continue
        refs = _git("for-each-ref", "--format=%(refname:short)", "refs/remotes/origin" if pre else "refs/heads", cwd=repo).split()
        for ref in refs:
            if ref.endswith("/HEAD") or (pre and ref == "origin/main"):
                continue
            new = []
            for ln in _git("ls-tree", "-r", ref, cwd=repo).splitlines():
                meta, path = ln.split("\t", 1)
                if path.startswith(WANT) and not BLOCK.search(path) and meta.split()[2] != _local_sha(path):
                    new.append(path)
            if new:
                info = _git("log", "-1", "--format=%cs %s", ref, cwd=repo).strip()[:70]
                out.append((info, name, ref.removeprefix("origin/"), new))
    rows = sorted([r for r in out if isinstance(r, tuple)], reverse=True)[:limit]
    text = [r for r in out if isinstance(r, str)]
    for info, name, br, new in rows:
        dirs = sorted({"/".join(p.split("/")[:2]) for p in new})
        text.append(f"- [{name}] {br} ({info})\n  이 앱에 없는/다른 파일 {len(new)}개: {', '.join(dirs[:6])}")
    if not rows:
        text.append("가져올 새 작업 없음")
    else:
        text.append("👉 가져오기: absorb <출처> <브랜치> <폴더나 파일>  (예: absorb link main skills/company_work_prompts.md)")
    return "\n".join(text)


def absorb(name, branch, paths):
    if name not in sources():
        return f"출처 이름을 확인해 주세요: {', '.join(sources())} (config.yaml → sources 에 추가 가능)"
    repo, pre = _repo(name)
    ref = pre + branch.removeprefix("origin/")
    if not re.fullmatch(r"[\w./-]+", branch) or not _git("rev-parse", "--verify", ref, cwd=repo):
        return f"브랜치를 못 찾았어요: {branch}"
    got, skip = [], []
    for p in paths:
        p = p.strip("/")
        if not p or ".." in p or BLOCK.search(p) or not p.startswith(WANT):
            skip.append(f"{p}(허용 안 됨: {', '.join(WANT)} 만)")
            continue
        for f in _git("ls-tree", "-r", "--name-only", ref, "--", p, cwd=repo).split("\n"):
            if not f or BLOCK.search(f):
                continue
            raw = _git("show", f"{ref}:{f}", cwd=repo, text=False)
            body = raw.decode("utf-8", "replace")
            if store.redact(body) != body:  # 키 모양 문자열이 있으면 가져오지 않음
                skip.append(f"{f}(키 의심)")
                continue
            dst = store.ROOT / f
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(raw)
            got.append(f)
    store.append_jsonl("imports.jsonl", {"ts": store.ts(), "source": name, "branch": branch, "files": got})
    return (f"✅ {len(got)}개 가져옴 ([{name}] {branch})" + (": " + ", ".join(got[:8]) if got else "")
            + (f"\n⏭ 건너뜀: {', '.join(skip[:8])}" if skip else "")
            + "\n👉 팀원에 스킬 장착: agents/<이름>.yaml 의 skills 에 파일 이름 추가")
