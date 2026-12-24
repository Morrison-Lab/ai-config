#!/usr/bin/env python3
"""Tests for scripts/github-mcp-server.sh (ai-config#6265).

No network: the download path is exercised with a fake `curl` on PATH, and the
launch path with a fake server binary that prints what it was given.

Run: python3 scripts/test_github_mcp_server.py
"""
import os
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
WRAPPER = os.path.join(HERE, "github-mcp-server.sh")

sys.path.insert(0, os.path.join(HERE, "lib"))
from findbash import isolated_bash  # noqa: E402
from shell_fixtures import sh_path, system_env  # noqa: E402


def write_exe(path, body):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)


def run(args, env_extra, path_dirs=()):
    bash, system_dirs = isolated_bash()
    env = {
        **system_env(),
        "HOME": env_extra.pop("HOME"),
        "PATH": os.pathsep.join([*path_dirs, *system_dirs]),
    }
    env.update(env_extra)
    return subprocess.run([bash, WRAPPER, *args], env=env, capture_output=True,
                          text=True, timeout=60, check=False)


def main():
    failures = []

    def check(name, cond, detail=""):
        if not cond:
            failures.append(f"{name}: {detail}")

    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        bindir = os.path.join(tmp, "bin")
        os.makedirs(bindir)

        # 1. A fake server binary receives the token and the default toolsets.
        fake = os.path.join(tmp, "fake-server")
        write_exe(fake, "#!/bin/sh\n"
                        'echo "args=$*"\n'
                        'echo "token=$GITHUB_PERSONAL_ACCESS_TOKEN"\n'
                        'echo "toolsets=$GITHUB_TOOLSETS"\n')
        r = run([], {"HOME": home, "GITHUB_MCP_SERVER_BIN": fake, "GH_TOKEN": "tok123"})
        check("launch exit", r.returncode == 0, r.stderr)
        check("launch stdio", "args=stdio" in r.stdout, r.stdout)
        check("launch token", "token=tok123" in r.stdout, r.stdout)
        check("launch toolsets", "toolsets=default,actions" in r.stdout, r.stdout)

        # 2. GITHUB_PERSONAL_ACCESS_TOKEN wins over GH_TOKEN; GITHUB_TOOLSETS is kept.
        r = run([], {"HOME": home, "GITHUB_MCP_SERVER_BIN": fake, "GH_TOKEN": "tok123",
                     "GITHUB_PERSONAL_ACCESS_TOKEN": "pat9", "GITHUB_TOOLSETS": "repos"})
        check("token precedence", "token=pat9" in r.stdout, r.stdout)
        check("toolsets override", "toolsets=repos" in r.stdout, r.stdout)

        # 3. No token anywhere fails loudly instead of sending a bare "Bearer ".
        # A fake `gh` that prints no token shadows any real, logged-in one.
        nogh = os.path.join(tmp, "nogh")
        os.makedirs(nogh)
        write_exe(os.path.join(nogh, "gh"), "#!/bin/sh\nexit 1\n")
        r = run([], {"HOME": home, "GITHUB_MCP_SERVER_BIN": fake}, path_dirs=[nogh])
        check("no token exit", r.returncode != 0, r.stdout)
        check("no token message", "no GitHub token" in r.stderr, r.stderr)
        check("no token server not run", "args=" not in r.stdout, r.stdout)

        # 4. A non-executable override fails loudly.
        r = run([], {"HOME": home, "GITHUB_MCP_SERVER_BIN": os.path.join(tmp, "missing"),
                     "GH_TOKEN": "t"})
        check("bad override", r.returncode != 0 and "not executable" in r.stderr, r.stderr)

        # 5. A download whose checksum does not match is refused and not installed.
        write_exe(os.path.join(bindir, "curl"), "#!/bin/sh\n"
                  'while [ $# -gt 0 ]; do if [ "$1" = -o ]; then echo junk > "$2"; fi; shift; done\n')
        scratch = os.path.join(tmp, "scratch")
        os.makedirs(scratch)
        # The script pins no checksum for Windows, so give it one to mismatch.
        pin = {"GITHUB_MCP_SERVER_SHA256": "0" * 64} if os.name == "nt" else {}
        r = run(["--fetch"], {"HOME": home, "TMPDIR": scratch, **pin}, path_dirs=[bindir])
        check("mismatch exit", r.returncode != 0, r.stdout)
        check("mismatch temp removed", os.listdir(scratch) == [], str(os.listdir(scratch)))
        check("mismatch message", "checksum mismatch" in r.stderr, r.stderr)
        cached = os.path.join(home, ".cache", "ai-config", "github-mcp-server", "2.3.0",
                              "github-mcp-server")
        check("mismatch not cached", not os.path.exists(cached), cached)

        # 6. An unpinned version is refused before any download.
        r = run(["--fetch"], {"HOME": home, "GITHUB_MCP_SERVER_VERSION": "9.9.9"},
                path_dirs=[bindir])
        check("unpinned version", r.returncode != 0 and "no pinned checksum" in r.stderr,
              r.stderr)

        # 7. A valid archive downloads, installs into the cache, and launches with
        # the token and `stdio`; a second launch reuses the cache without curl.
        import hashlib
        import tarfile
        stage = os.path.join(tmp, "stage")
        os.makedirs(stage)
        write_exe(os.path.join(stage, "github-mcp-server"), "#!/bin/sh\n"
                  'echo "args=$*"\n'
                  'echo "token=$GITHUB_PERSONAL_ACCESS_TOKEN"\n')
        archive = os.path.join(tmp, "good.tar.gz")
        with tarfile.open(archive, "w:gz") as tf:
            tf.add(os.path.join(stage, "github-mcp-server"), arcname="github-mcp-server")
        with open(archive, "rb") as fh:
            good_sha = hashlib.sha256(fh.read()).hexdigest()
        goodbin = os.path.join(tmp, "goodbin")
        os.makedirs(goodbin)
        write_exe(os.path.join(goodbin, "curl"), "#!/bin/sh\n"
                  'while [ $# -gt 0 ]; do if [ "$1" = -o ]; then cp "' + sh_path(archive) + '" "$2"; fi; shift; done\n')
        good_env = {"GITHUB_MCP_SERVER_VERSION": "0.0.0-test",
                    "GITHUB_MCP_SERVER_SHA256": good_sha, "GH_TOKEN": "tok7"}
        r = run([], {"HOME": home, **good_env}, path_dirs=[goodbin])
        check("success exit", r.returncode == 0, r.stderr)
        check("success stdio", "args=stdio" in r.stdout, r.stdout)
        check("success token", "token=tok7" in r.stdout, r.stdout)
        good_cached = os.path.join(home, ".cache", "ai-config", "github-mcp-server",
                                   "0.0.0-test", "github-mcp-server")
        check("success cached", os.access(good_cached, os.X_OK), good_cached)
        failbin = os.path.join(tmp, "failbin")
        os.makedirs(failbin)
        write_exe(os.path.join(failbin, "curl"), "#!/bin/sh\necho curl-called >&2\nexit 7\n")
        r = run([], {"HOME": home, **good_env}, path_dirs=[failbin])
        check("cache reuse exit", r.returncode == 0, r.stderr)
        check("cache reuse no curl", "curl-called" not in r.stderr, r.stderr)
        check("cache reuse launch", "args=stdio" in r.stdout, r.stdout)

        # 8. On a normal launch (no --fetch), a checksum-matching archive that
        # tar cannot extract from stops the wrapper: nothing is installed or run.
        # The launch path calls download inside $(...), where bash clears errexit.
        stage_bad = os.path.join(tmp, "stage-bad")
        os.makedirs(stage_bad)
        write_exe(os.path.join(stage_bad, "github-mcp-server"), "#!/bin/sh\necho args=$*\n")
        bad_archive = os.path.join(tmp, "bad.tar.gz")
        with tarfile.open(bad_archive, "w:gz") as tf:
            tf.add(os.path.join(stage_bad, "github-mcp-server"), arcname="something-else")
        with open(bad_archive, "rb") as fh:
            bad_sha = hashlib.sha256(fh.read()).hexdigest()
        badbin = os.path.join(tmp, "badbin")
        os.makedirs(badbin)
        write_exe(os.path.join(badbin, "curl"), "#!/bin/sh\n"
                  'while [ $# -gt 0 ]; do if [ "$1" = -o ]; then cp "' + sh_path(bad_archive) + '" "$2"; fi; shift; done\n')
        r = run([], {"HOME": home, "GITHUB_MCP_SERVER_VERSION": "0.0.0-bad",
                     "GITHUB_MCP_SERVER_SHA256": bad_sha, "GH_TOKEN": "tok8"},
                path_dirs=[badbin])
        check("extract fail exit", r.returncode != 0, r.stdout)
        check("extract fail message", "could not extract" in r.stderr, r.stderr)
        check("extract fail not run", "args=" not in r.stdout, r.stdout)
        bad_cached = os.path.join(home, ".cache", "ai-config", "github-mcp-server",
                                  "0.0.0-bad", "github-mcp-server")
        check("extract fail not cached", not os.path.exists(bad_cached), bad_cached)

    if failures:
        print("FAIL")
        for f in failures:
            print("  " + f)
        return 1
    print("ok: 8 cases")
    return 0


if __name__ == "__main__":
    sys.exit(main())
