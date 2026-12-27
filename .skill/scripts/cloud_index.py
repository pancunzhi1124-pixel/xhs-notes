"""Private, append-only set of content/template pairs. No documents or paths."""
import os
import re
import subprocess
import tempfile
from uuid import uuid4

from visual_codes import check_colors
from content_memory import verify

REMOTE = "https://github.com/pancunzhi1124-pixel/xhs-notes-memory.git"
INDEX = "used.v1"
MARKER = "xhs-notes/1"
ID = re.compile(r"[a-f0-9]{32}")
CODE = re.compile(r"[a-z0-9_-]{1,32}")


def encode(records):
    lines = [MARKER]
    for key, values in sorted(records.items()):
        if not ID.fullmatch(key) or not values or not all(CODE.fullmatch(v) for v in values):
            raise ValueError("模板记忆只接受内容指纹和模板编号")
        lines.append(key + " " + " ".join(sorted(values)))
    return ("\n".join(lines) + "\n").encode("ascii")


def decode(data):
    try:
        lines = data.decode("ascii").splitlines()
        records = {}
        for line in lines[1:]:
            key, *values = line.split()
            records[key] = set(values)
        if encode(records) == data:
            return records
    except ValueError:
        pass
    raise SystemExit("云端模板记忆格式异常，停止出图，保留原记录。")


def _git(cwd, *args, data=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never",
               GIT_AUTHOR_NAME="xhs-notes", GIT_COMMITTER_NAME="xhs-notes",
               GIT_AUTHOR_EMAIL="xhs-notes@users.noreply.github.com",
               GIT_COMMITTER_EMAIL="xhs-notes@users.noreply.github.com")
    for key in ("GIT_DIR","GIT_WORK_TREE","GIT_INDEX_FILE","GIT_COMMON_DIR","GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES","GIT_SHALLOW_FILE"):
        env.pop(key, None)
    try:
        p = subprocess.run(["git", "-c", "credential.interactive=never", *args],
                           cwd=cwd, input=data, env=env, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        raise SystemExit("无法运行 Git 或请求超时。请检查 Git、网络和私有记忆库的登录。")
    if p.returncode:
        raise SystemExit("无法同步私有模板记忆，已停止。请检查网络、Git 登录和仓库读写权限。")
    return p.stdout


class Cloud:
    """Use a temporary bare repository; only the index blob is ever written."""
    def __init__(self, remote=REMOTE):
        self.remote = remote

    def _read(self, directory):
        _git(directory, "init", "--quiet", "--bare")
        _git(directory, "fetch", "--quiet", "--depth=1", "--no-tags", self.remote, "refs/heads/main")
        commit = _git(directory, "rev-parse", "FETCH_HEAD").decode().strip()
        return commit, decode(_git(directory, "show", commit + ":" + INDEX))

    def read(self):
        with tempfile.TemporaryDirectory(prefix="notes-index-") as d:
            return self._read(d)[1]

    def add(self, additions):
        """Fast-forward only. Recheck after a race, never overwrite another writer."""
        if not additions:
            return
        encode(additions)
        transaction = uuid4().hex
        with tempfile.TemporaryDirectory(prefix="notes-index-") as d:
            parent, records = self._read(d)
            for attempt in range(4):
                for key, values in additions.items():
                    if records.get(key, set()) & values:
                        raise SystemExit("模板已在其他批次使用，未交付重复图片。请重新查询模板记忆。")
                    check_colors(records.get(key, set()), values)
                    verify(records.get(key, set()), values, warn=False)
                    records.setdefault(key, set()).update(values)
                _git(d, "read-tree", parent)
                blob = _git(d, "hash-object", "-w", "--stdin", data=encode(records)).decode().strip()
                _git(d, "update-index", "--add", "--cacheinfo", "100644", blob, INDEX)
                tree = _git(d, "write-tree").decode().strip()
                commit = _git(d, "-c", "commit.gpgsign=false", "commit-tree", tree, "-p", parent,
                              "-m", "Record layouts "+transaction).decode().strip()
                try:
                    _git(d, "push", "--quiet", self.remote, commit + ":refs/heads/main")
                    return
                except SystemExit:
                    head, records = self._read(d)
                    if head == commit:  # Push succeeded but acknowledgement was lost.
                        return
                    if head == parent:
                        raise
                    parent = head
            raise SystemExit("云端模板记忆正被其他设备更新，请稍后重试。")
