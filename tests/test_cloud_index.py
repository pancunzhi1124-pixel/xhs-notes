"""Local Git only. Run with python -B -I tests/test_cloud_index.py."""
from base64 import b32encode
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".skill" / "scripts"))
from cloud_index import Cloud, INDEX, encode

DECK = "a" * 32
OTHER = "b" * 32


class CloudIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="notes-index-test-")
        self.addCleanup(tmp.cleanup)
        self.remote = Path(tmp.name) / "isolated.git"
        self.remote.mkdir()
        # Ignore user Git configuration, redirects, worktrees and credentials.
        # Pin the timestamp so identical writes in the same second are tested.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_ALLOW_PROTOCOL="file", GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
                   GIT_AUTHOR_NAME="Local", GIT_COMMITTER_NAME="Local",
                   GIT_AUTHOR_EMAIL="local@example.invalid",
                   GIT_COMMITTER_EMAIL="local@example.invalid",
                   GIT_AUTHOR_DATE="1700000000 +0000",
                   GIT_COMMITTER_DATE="1700000000 +0000")
        # Avoid mutating the parent environment (Windows drops empty values).
        run = subprocess.run
        def isolated_run(args, **kwargs):
            kwargs["env"] = env
            return run(args, **kwargs)
        isolated = patch.object(subprocess, "run", isolated_run)
        isolated.start()
        self.addCleanup(isolated.stop)
        self.git("init", "--bare", "--quiet", "--initial-branch=main")
        self.seed(encode({}))
        self.a = Cloud(remote=str(self.remote))
        self.b = Cloud(remote=str(self.remote))

    def git(self, *args, data=None):
        return subprocess.run(["git", *args], cwd=self.remote, input=data,
                              capture_output=True, check=True, timeout=20).stdout.strip().decode("ascii")

    def seed(self, payload):
        blob = self.git("hash-object", "-w", "--stdin", data=payload)
        tree = self.git("mktree", data=f"100644 blob {blob}\t{INDEX}\n".encode("ascii"))
        commit = self.git("commit-tree", tree, "-m", "Fixture")
        self.git("update-ref", "refs/heads/main", commit)
        return commit

    def test_two_devices_share_only_the_template_index(self):
        self.assertEqual(self.a.read(), {})
        self.a.add({DECK: {"p14", "p2"}})
        self.assertEqual(self.b.read(), {DECK: {"p14", "p2"}})
        self.b.add({DECK: {"p6g"}, OTHER: {"p14"}})
        expected = {DECK: {"p14", "p2", "p6g"}, OTHER: {"p14"}}
        self.assertEqual(self.a.read(), expected)
        self.assertEqual(self.b.read(), expected)
        self.assertEqual(self.git("ls-tree", "--name-only", "main"), INDEX)
        head = self.git("rev-parse", "main")
        with self.assertRaises(SystemExit):
            self.a.add({OTHER: {"unused"}, DECK: {"p2"}})
        self.assertEqual(self.git("rev-parse", "main"), head)
        self.assertEqual(self.b.read(), expected)

    def race(self, second, first_code="p14"):
        # Both machines read the very same parent. The second push runs only
        # after the first was accepted, deterministically exercising stale data.
        ready = Barrier(2, timeout=30)
        pushed = Event()
        initial_heads = []

        def writer(client, first, code):
            original = client._read
            def read(directory):
                snapshot = original(directory)
                if not getattr(read, "started", False):
                    read.started = True
                    initial_heads.append(snapshot[0])
                    ready.wait()
                    if not first and not pushed.wait(timeout=30):
                        raise TimeoutError("First writer failed to finish")
                return snapshot
            try:
                with patch.object(client, "_read", read):
                    client.add({DECK: {code}})
            finally:
                if first:
                    pushed.set()

        with ThreadPoolExecutor(max_workers=2) as pool:
            left = pool.submit(writer, self.a, True, first_code)
            right = pool.submit(writer, self.b, False, second)
            left.result(timeout=60)
            self.assertEqual(len(initial_heads), 2)
            self.assertEqual(*initial_heads)
            right.result(timeout=60)

    def test_concurrent_distinct_templates_merge(self):
        self.race("p2")
        self.assertEqual(self.b.read(), {DECK: {"p14", "p2"}})
        self.assertEqual(self.git("rev-list", "--count", "main"), "3")

    def test_concurrent_same_template_rejected_even_in_same_second(self):
        with self.assertRaisesRegex(SystemExit, "模板.*(使用|重复|占用)"):
            self.race("p14")
        self.assertEqual(self.a.read(), {DECK: {"p14"}})
        self.assertEqual(self.git("rev-list", "--count", "main"), "2")

    def test_concurrent_distinct_layouts_cannot_reuse_palette(self):
        first = "z1111111" + "a" * 24
        second = "z1222222" + "a" * 24
        with self.assertRaisesRegex(SystemExit, "配色"):
            self.race(second, first_code=first)
        self.assertEqual(self.a.read(), {DECK: {first}})
        self.assertEqual(self.git("rev-list", "--count", "main"), "2")
        # Change all four RGB colors, preserving the second layout and style.
        changed = "z1222222" + b32encode(b"\xff" * 12 + b"\0" * 3).decode("ascii").lower()
        self.b.add({DECK: {changed}})
        self.assertEqual(self.a.read(), {DECK: {first, changed}})
        self.assertEqual(self.git("rev-list", "--count", "main"), "3")

    def test_bad_remote_rejected_without_repair_or_overwrite(self):
        bad = [b"", b"unknown/2\n", b"xhs-notes/1\n\xff\n",
               b"xhs-notes/1\nname.pptx p14\n",
               f"xhs-notes/1\n{DECK} p14 p14\n".encode("ascii")]
        for raw in bad:
            with self.subTest(raw=raw):
                head = self.seed(raw)
                with self.assertRaisesRegex(SystemExit, "格式"):
                    self.a.read()
                with self.assertRaisesRegex(SystemExit, "格式"):
                    self.b.add({DECK: {"p2"}})
                self.assertEqual(self.git("rev-parse", "main"), head)

    def test_bad_addition_rejected_and_index_intact(self):
        head = self.git("rev-parse", "main")
        for additions in ({"filename": {"p14"}}, {DECK: {"../name"}}, {DECK: set()}):
            with self.assertRaises(ValueError):
                self.a.add(additions)
        self.assertEqual(self.git("rev-parse", "main"), head)
        self.assertEqual(self.b.read(), {})


if __name__ == "__main__":
    unittest.main()
