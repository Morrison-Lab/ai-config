#!/usr/bin/env python3
"""Tests for scripts/lib/shellcmd.py.

The module is a shell-command classifier used by a DENY guard, so its blind
spots become that guard's silences. Two families carry the weight:

  * QUOTING -- the whole reason this is an argv split. A `git push` inside a
    commit message, a heredoc body, or an `echo` must never be a command word.
  * WRAPPERS -- the whole reason `strip_env` exists. A spelling that
    `hooks/no-push-without-self-review.py` resolves and this module does not is
    a call that guard denies while its partner stays silent, which is precisely
    the failure the partner exists to prevent.

Run:  python3 scripts/test_shellcmd.py
"""
import os
import py_compile
import re
import sys
import tempfile
import time
import warnings

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))

import shellcmd  # noqa: E402

failures = []


def check(label, got, want):
    if got != want:
        failures.append(f"{label}: got {got!r}, want {want!r}")


def descends_to(command, nested):
    """Is `nested` among the command lines the descent reaches from `command`?

    Membership rather than an exact list, because `nested_shell_commands`
    deliberately OVER-DETECTS: when the program is a shell and a `-c`-shaped
    flag is present, every later token is a candidate. A candidate that is not
    a command line costs the caller one scan that finds nothing, while a missed
    one is an unguarded destructive command -- so the contract is "reaches at
    least", not "reaches exactly".
    """
    return nested in shellcmd.shell_c_expansions(command)[1:]


def subs(command, lift=False):
    """The ordered git subcommands the splitter finds at command positions."""
    cmds = shellcmd.simple_commands(command, lift)
    if cmds is None:
        return None
    out = []
    for argv in cmds:
        parsed = shellcmd.git_subcommand(argv)
        if parsed is not None:
            out.append(parsed[0])
    return out


# ------------------------------------------------------------- splitting

check("plain separators",
      subs("git add -A && git commit -m x; git push"),
      ["add", "commit", "push"])
check("newline separators", subs("git commit -m x\ngit push"),
      ["commit", "push"])
check("backslash continuation is joined",
      subs("git commit \\\n  -m x\ngit push"), ["commit", "push"])
check("subshell parens split", subs("(git commit -m x; git push)"),
      ["commit", "push"])
check("a command with a $'...' string is read without it",
      shellcmd.simple_commands(r"git commit -m $'it\'s; git push' && git status"),
      [["git", "commit", "-m", "[...]"], ["git", "status"]])
check("a $'...' string with no escaped quote keeps its words", shellcmd.simple_commands("git commit -m $'a b'"),
      [["git", "commit", "-m", "$a b"]])
check("a later quote cannot hide the command after a $'...' string",
      subs(r"git commit -m $'it\'s' && git push && echo \'ok"), ["commit", "push"])
check("a # that ends a $(...) word starts no comment before a $'...' string",
      subs(r"echo $(true)#x; git commit -m $'it\'s' && git push && echo \'done"), ["commit", "push"])
check("a heredoc opener with a word after it hides nothing",
      subs("cat <<EOF file\nEOF\ngit commit -m a && git push"), ["commit", "push"])
check("a comment scan that is not for shlex keeps the text of a $'...' string",
      shellcmd._comment_free(r"echo $'it\'s # x' # y"), r"echo $'it\'s # x' ")
for name, text in (("single quotes", r"grep 'a$' f && git push && echo \'x 'b'"),
                   ("double quotes", r"""grep "a$'" f && git push && echo \' "b" """),
                   ("a comment", "ls # $'\ngit push && echo \\'x 'b'"),
                   ("a heredoc", "cat <<EOF\n$'\nEOF\ngit push && echo \\'x 'b'")):
    check(f"a $' in {name} opens no string", subs(text), ["push"])
# Quotes inside an expansion in double quotes are its own (ai-config#7037). bash
# runs a commit, a push and an echo for each of these, and the message is one word.
for name, expansion in (
        ("an apostrophe", """$(echo "it's")"""),
        ("a push named in a string", """$(printf "%s" "fix; git push later")"""),
        ("a parenthesis in double quotes", """$(echo "a)" "it's")"""),
        ("a parenthesis in single quotes", """$(echo ')' "it's")"""),
        ("a parenthesis in a $'...' string", r"""$(echo $'\')' "it's")"""),
        ("a subshell", """$( (echo "a b"); echo "it's")"""),
        ("a here-string", """$(grep a <<<"it's")"""),
        ("a word that ends in case", """$(echo lowercase "it's")"""),
        ("a comment", """$(echo "a" # it's :)\n echo "it's")"""),
        ("an expansion in an expansion", """$(echo $(echo ")") "it's")"""),
        ("an expansion in a string", """$(echo "$(echo "it's )")")"""),
        ("backticks", """`echo "it's"`"""),
        ("backticks in an expansion", """$(echo `# it's` "a b")"""),
        ("an escaped quote", r"""$(echo \" "it's")""")):
    check(f"{name} inside a quoted expansion",
          shellcmd.simple_commands(f"""git commit -m "{expansion}" && git push && echo "that's" """),
          [["git", "commit", "-m", expansion.replace("\n", ";")], ["git", "push"], ["echo", "that's"]])
check("a push named inside a quoted expansion is text",
      subs("""git commit -m "$(printf "%s" "fix; git push later")" """), ["commit"])
check("a quoted expansion stays one word, as written",
      shellcmd.simple_commands(r"""echo "$(printf "%s\n" "x y")" z""", lift=True),
      [["printf", r"%s\n", "x y"], ["echo", r'$(printf "%s\n" "x y")', "z"]])
check("a continued line inside a quoted expansion is joined",
      shellcmd.simple_commands('echo "$(ls \\\n "a b")"', lift=True), [["ls", "a b"], ["echo", '$(ls   "a b")']])
check("a # in a quoted expansion starts no comment for a plain scan",
      shellcmd._comment_free("""echo "$(echo "a #b")" # c"""), """echo "$(echo "a #b")" """)
check("an expansion that never closes is read flat", subs('echo "$(a" && git push'), ["push"])
check("expansions nested past the limit return", shellcmd.simple_commands('echo "' + "$(" * 5000 + '"'), [["echo", "$(" * 5000]])
for name, text, want in (
        ("a quoted backtick in a pattern", """a="${x//'`'/}"; git push; b="${y//'`'/}" """, ["push"]),
        ("a $'...' backtick in a pattern", """a="${x//$'`'/}"; git push; b="${y//$'`'/}" """, ["push"]),
        ("a quoted brace in an unquoted pattern", """echo "$(echo ${x%'}'})" && git push && echo 'a)' "b" """, ["push"]),
        ("a quoted quote before an unclear one", """echo "${x%"'"} ${x%'"'}" '$' && git push""", ["push"]),
        ("a quoted backtick in a default", """a="${x:-'`'}"; git push; b="${y:-'`'}" """, ["push"]),
        ("a quoted backtick after a nested subscript", """a="${a[${#a[@]}-1]//'`'/}"; git push; b="${b//'`'/}" """, ["push"]),
        ("a string in a default", """git commit -m "${x:-"it's }"}" && git push""", ["commit", "push"]),
        ("an apostrophe that a POSIX shell takes as text", """echo "${x:-it's}" && git push && echo 'x}'"b" """, ["push"]),
        ("the same in a nested default", """echo "${x:-${y:-it's}}" && git push && echo 'x}}'"b" """, ["push"]),
        ("a quoted brace in an unquoted default", """echo "$(echo ${y:-${x:-'}'}})" && git push && echo 'a})' "b" """, ["push"]),
        ("the word case before a later esac", """echo "$(echo if case )"; git push; echo "x; esac)" """, ["push"]),
        ("a case pattern", """echo "$(case x in x) echo a;; esac)" && git push""", ["push"]),
        ("a case pattern between two apostrophes", """echo "$(case "it's" in x) echo "that's";; esac)" && git push""", ["push"]),
        ("a heredoc whose delimiter has a blank", """echo "$(cat <<'E O'\nit's\nE O\n)" && git push && echo 'b)' "c" """, ["push"])):
    check(f"{name} hides no push", subs(text), want)
check("""a quoted `"` in "${...}" stays unreadable""",
      shellcmd.simple_commands("""git commit -m "${x%'"'}" && git push"""), None)
check("a quoted default loses its quotes, as before",
      shellcmd.simple_commands("""ls "${d:-"/usr"}" """), [["ls", "${d:-/usr}"]])
check("an escaped quote or backslash in a default loses its escape",
      shellcmd.simple_commands(r'''bash -c "ls ${d:-\"/usr\"} ${d:-\\/usr} ${d:-\$x}" '''),
      [["bash", "-c", r'ls ${d:-"/usr"} ${d:-\/usr} ${d:-\$x}']])
# A command that bash runs inside `"$(...)"` or backticks comes before its holder (ai-config#7972).
PUSH = ["git", "push"]
for name, text, want in (
        ("a quoted substitution", 'echo "$(git push)"', [PUSH, ["echo", "$(git push)"]]),
        ("one in an assignment", 'x="$(git push)" ls', [PUSH, ["x=$(git push)", "ls"]]),
        ("one inside another", 'echo "$(ls "$(git push)")"',
         [PUSH, ["ls", "$(git push)"], ["echo", '$(ls "$(git push)")']]),
        ("one in an unquoted one", 'echo $(ls "$(git push)")', [["echo", "$"], PUSH, ["ls", "$(git push)"]]),
        ("one in a default", 'echo "${x:-"$(git push)"}"', [PUSH, ["echo", "${x:-$(git push)}"]]),
        ("one in arithmetic", 'echo "$(( $(git push) + 1 ))"', [PUSH, ["echo", "$(( $(git push) + 1 ))"]]),
        ("one that starts with a subshell", 'echo "$((git push); (ls))"',
         [PUSH, ["ls"], ["echo", "$((git push); (ls))"]]),
        ("quoted backticks", 'echo "`git push`"', [PUSH, ["echo", "`git push`"]]),
        ("backticks in quoted backticks", r'echo "`ls \`git push\``"',
         [PUSH, ["ls", "`git push`"], ["echo", r"`ls \`git push\``"]]),
        ("an escaped quote in quoted backticks", r'echo "`ls \"a b\"`"', [["ls", "a b"], ["echo", r'`ls \"a b\"`']]),
        ("unquoted backticks", "x=`git push`; ls", [PUSH, ["x=`git push`"], ["ls"]]),
        ("unquoted backticks that hold a list", "x=`ls; git push`a b", [["ls"], PUSH, ["x=`ls; git push`a", "b"]]),
        ("an escaped quote in unquoted backticks", r'echo `ls \"`', [["ls", '"'], ["echo", r'`ls \"`']]),
        ("backticks after empty ones", "echo ``; ls `date`", [["echo", "``"], ["date"], ["ls", "`date`"]]),
        ("backticks before a `#` in their word", "echo `date`#b; ls", [["date"], ["echo", "`date`#b"], ["ls"]]),
        ("one after the word `in`", 'echo in; ls "$(date)"', [["echo", "in"], ["date"], ["ls", "$(date)"]]),
        ("one after the word `case`", 'echo case; ls "$(date)"', [["echo", "case"], ["date"], ["ls", "$(date)"]]),
        ("two in one command", 'echo "$(ls)" "$(git push)"', [["ls"], PUSH, ["echo", "$(ls)", "$(git push)"]]),
        ("one after a redirection", 'ls 2>&1 "$(git push)"', [PUSH, ["ls", "2", ">&", "1", "$(git push)"]]),
        ("one after a quoted semicolon", 'echo "a; $(git push)"', [PUSH, ["echo", "a; $(git push)"]]),
        ("two pairs of backticks", "echo `ls`; pwd; echo `git push`",
         [["ls"], ["echo", "`ls`"], ["pwd"], PUSH, ["echo", "`git push`"]]),
        ("one after a comment that it holds", 'echo "$(ls # it\'s\ngit push)"',
         [["ls"], PUSH, ["echo", "$(ls # it's;git push)"]]),
        ("a nested shell in one", 'x="$(bash -c "cd /x; git push")"',
         [["bash", "-c", "cd /x; git push"], ['x=$(bash -c "cd /x; git push")']]),
        ("a `$(<file)`", 'echo "$(<f)"', [["<", "f"], ["echo", "$(<f)"]])):
    check(f"{name} runs its commands first", shellcmd.simple_commands(text, lift=True), want)
for name, text in (("single quotes", "echo '$(git push)' '`git push`'"), ("an escaped dollar", r'echo "\$(git push)"'),
                   ("an escaped dollar in a default", r'echo "${x:-\$(git push)}"'),
                   ("escaped backticks", r'echo "\`git push\`" \`git push\`'), ("arithmetic", 'echo "$((git push))"'),
                   ("a heredoc in a message", "echo \"$(cat <<'EOF'\ngit push\nEOF\n)\"")):
    check(f"a push in {name} is not run", subs(text, lift=True), [])
check("a substitution in a command whose quotes are unclear stays text",
      shellcmd.simple_commands("""echo "$(git push)" "${y:-it's}" """, lift=True), [["echo", "$(git push)", "${y:-it's}"]])
check("a substitution that cannot be read hides no later command", subs("""echo "`ls 'a`"; git push""", lift=True), ["push"])
check("without `lift`, a substitution stays in its word",
      shellcmd.simple_commands('echo "$(git push)" `ls`'), [["echo", "$(git push)", "`ls`"]])
check("shell_tokens leaves a substitution in its word", shellcmd.shell_tokens('echo "$(git push)"'),
      ["echo", "$(git push)"])
check("a substitution runs where its command does, in a subshell of its own",
      shellcmd.simple_commands_with_scope('cd /a && (ls; x="$(cd /b; git push)") && pwd', lift=True),
      [((0,), ["cd", "/a"]), ((0, 1), ["ls"]), ((0, 1, 2), ["cd", "/b"]), ((0, 1, 2), PUSH),
       ((0, 1), ["x=$(cd /b; git push)"]), ((0,), ["pwd"])])
for paren in "()":
    check(f"a quoted {paren} inside a substitution leaves the scope around it alone",
          shellcmd.simple_commands_with_scope(f'(ls "$(echo "{paren}")"; git push); pwd', lift=True)[-3:],
          [((0, 1), ["ls", f'$(echo "{paren}")']), ((0, 1), PUSH), ((0,), ["pwd"])])
for given, ops in (("ls || x {}", ["||", "||"]), ("ls &&\nx {}", ["&&;", "&&"]), ("ls && \nx {}", ["&&", ";", "&&"]), ("ls | x {}", ["|", "|"]), ("(ls)||x {}", ["||", "||"]),
                   ("ls & x {}", ["&", ";"]), ("ls\nx {}", [";", ";"]), ("ls || x; y {}", ["||", ";", ";"])):
    got = [t.strip("()") for t in shellcmd.shell_tokens(given.format('"$(pwd)"'), lift=True) if set(t) <= set("|&;()")]
    check(f"the command that holds a substitution follows the same operator in {given!r}", [t for t in got if t], ops)
for given in ('case x in "$(pwd)") ls;; esac', 'case x in\n"$(pwd)") ls;; esac', 'case x in a) ls;; \n "$(pwd)") ls;; esac',
              'case x in a) ls;; b|"$(pwd)") ls;; esac'):
    lifted = shellcmd.live_text(given, lift=True)
    check(f"nothing is written at the pattern in {given!r}", re.search(r"(;;|\bin|\|)\s*\( pwd", lifted), None)
    check(f"the command in the pattern is listed in {given!r}", "( pwd ) ;" in lifted, True)
check("a command after `esac` is where it was", shellcmd.live_text('case x in a) ls;; esac; y "$(pwd)"', lift=True),
      'case x in a) ls;; esac; ( pwd ) ;  y "$(pwd)"')
check("a script piped to a shell inside a substitution is read",
      shellcmd.stdin_shell_scripts('x="$(echo "git push" | bash)"', lift=True), [("git push", ["bash"])])
check("a shell's `-c` line inside a substitution is found with `lift`",
      [shellcmd.shell_c_expansions('x="$(bash -c "git push")"', lift=lift)[1:] for lift in (True, False)], [["git push"], []])
check("a substitution in a later stage leaves the pipeline readable",
      shellcmd.stdin_shell_scripts('echo "git push" | X="$(ls)" bash', lift=True), [("git push", ["X=$(ls)", "bash"])])
deep = "ls"
for _ in range(24):
    deep = f'echo "$({deep})"'
began = time.monotonic()
shellcmd.live_text("echo " + "case " * 20000 + "; " + "case in; " * 2000 + 'ls "$(ls)"', lift=True)
check("substitutions nested 24 deep are all read", len(shellcmd.simple_commands(deep, lift=True)), 25)
check("and quickly", time.monotonic() - began < 5, True)
check("a quoted value after a subscript loses its quotes",
      shellcmd.simple_commands("""ls "${a[0]="/usr"}" """), [["ls", "${a[0]=/usr}"]])
check("a quoted pattern keeps its quotes",
      shellcmd.simple_commands("""echo "${x#"#"}" "${y/"-"/"+"}" && git push"""),
      [["echo", '${x#"#"}', '${y/"-"/"+"}'], ["git", "push"]])
check("one unclear expansion returns the whole command to flat quotes",
      shellcmd.simple_commands("""echo "$(printf "a; git push b")" "${y:-it's}" """),
      [["echo", "$(printf a"], ["git", "push", "b)", "${y:-it's}"]])
check("words in order are found past other text",
      shellcmd.words_in_order(r"git -C a commit -m $'it\'s' && git push", "git", "commit", "git", "push"), True)
for program in ("$GIT", "${GIT}", "/usr/bin/git", "git.exe"):
    check(f"{program} counts as git", shellcmd.words_in_order(f"{program} push", "git", "push"), True)
check("words in another order are not found",
      shellcmd.words_in_order("git push && git commit", "git", "commit", "git", "push"), False)
for name, command, want in (
    ("plain commands", "a b && c | d; e", [["a", "b"], ["c"], ["d"], ["e"]]),
    ("$(...) stays in its command", "gh api -F b=$(cat f) x", [["cat", "f"], ["gh", "api", "-F", "b=$()", "x"]]),
    ("two commands in a $(...)", "a $(b; c | d) e", [["b"], ["c"], ["d"], ["a", "$()", "e"]]),
    ("nested $(...)", "a $(b $(c) d) e", [["c"], ["b", "$()", "d"], ["a", "$()", "e"]]),
    ("$((...))", "a $((1+1)) b", [["1+1"], ["a", "$()", "b"]]),
    ("<(...)", "a --input <(b c) d", [["b", "c"], ["a", "--input", "<()", "d"]]),
    ("an assignment before the command", "X=1 Y=$(a b) c d", [["a", "b"], ["X=1", "Y=$()", "c", "d"]]),
    ("an array", "x=(a b); c", [["x=()"], ["c"]]),
    ("an array over lines", "x=(\na b\n$(c d)\n)\ne", [["c", "d"], ["x=()"], ["e"]]),
    ("text after the )", "a $(pwd)/x", [["pwd"], ["a", "$()", "/x"]]),
    ("a subshell is no argument", "(a b) && (c)", [["a", "b"], ["c"]]),
    ("a subshell with a redirection", "(a b)>f; c", [["a", "b"], [">", "f"], ["c"]]),
    ("2>&1 and &> end nothing", "a 2>&1 b &>c", [["a", "2", ">&", "1", "b", "&>", "c"]]),
    ("a function", "f() { a; }; b", [["f"], ["{", "a"], ["}"], ["b"]]),
    ("an empty argument", "a '' b", [["a", "", "b"]]),
    ("an open (", "a $(b", [["b"], ["a", "$"]]),
    ("a stray )", "a) b", [["a"], ["b"]]),
    ("a parse error", "a 'b", None),
):
    check(f"whole_commands: {name}", shellcmd.whole_commands(command), want)
    with_texts = shellcmd.commands_with_heredocs(command)
    check(f"commands_with_heredocs, no heredoc: {name}",
          with_texts and [argv for argv, texts in with_texts if not texts], want)
for name, command, want in (
    ("one for each of two commands", "cat > f <<A && gh x <<B\na\nA\nb; c\nB\nd",
     [(["cat", ">", "f", "<<"], ["a\n"]), (["gh", "x", "<<"], ["b; c\n"]), (["d"], [])]),
    ("two for one command", "a <<A <<-'B' b\n1\nA\n\t2\n\tB",
     [(["a", "<<", "<<", "b"], ["1\n", "\t2\n"])]),
    ("in a quoted substitution", "a \"$(cat <<'A'\nit's \"b\"; c\nA\n)\" && d",
     [(["a", "$(cat  << \n)"], ["it's \"b\"; c\n"]), (["d"], [])]),
    ("in an unquoted substitution", "a $(cat <<A\nb\nA\n) c",
     [(["cat", "<<"], ["b\n"]), (["a", "$()", "c"], [])]),
    ("in a pipe", "cat <<A | b\n1\nA", [(["cat", "<<"], ["1\n"]), (["b"], [])]),
    ("quoted << opens none", "echo '<<A' <<B\n1\nB", [(["echo", "<<A", "<<"], ["1\n"])]),
    ("no terminator", "a <<A\nb", [(["a", "<<"], ["b"])]),
    ("no body", "a <<A", [(["a", "<<"], [])]),
    ("a quoted newline stays", "a 'b\nc'\nd", [(["a", "b\nc"], []), (["d"], [])]),
    ("a parse error", "a 'b", None),
):
    check(f"commands_with_heredocs: {name}", shellcmd.commands_with_heredocs(command), want)
check("words_from finds a program behind any wrapper",
      shellcmd.words_from(["flock", "/tmp/l", "/usr/bin/gh", "pr", "comment"], "gh"),
      ["/usr/bin/gh", "pr", "comment"])
check("words_from without the program", shellcmd.words_from(["git", "push"], "gh"), [])
check("commands_with_heredocs, lifted: the text is the inner command's and the holder's",
      shellcmd.commands_with_heredocs('u="$(a - <<A\nb\nA\n)"; c', lift=True),
      [(["a", "-", "<<"], ["b\n"]), (["u=$(a -  << \n)"], ["b\n"]), (["c"], [])])
for name, command, want in (
    ("bash -c", "bash -c 'a; b'", [["bash", "-c", "a; b"], ["a"], ["b"]]),
    ("options before -c", "env A=1 bash -x -euo pipefail -c 'a b'",
     [["env", "A=1", "bash", "-x", "-euo", "pipefail", "-c", "a b"], ["a", "b"]]),
    ("a heredoc after clustered options", "bash -euo pipefail <<E\na b\nE",
     [["bash", "-euo", "pipefail", "<<"], ["a", "b"]]),
    ("operands after the -c string", "bash -c 'a \"$1\"' _ 'b c'",
     [["bash", "-c", 'a "$1"', "_", "b c"], ["a", "$1"]]),
    ("a script's own -c", "bash -x f.sh -c 'a b'", [["bash", "-x", "f.sh", "-c", "a b"]]),
    ("a file named -c", "bash -- -c 'a b'", [["bash", "--", "-c", "a b"]]),
    ("a redirection before -c", "bash 2>&1 -c 'a b'",
     [["bash", "2", ">&", "1", "-c", "a b"], ["a", "b"]]),
    ("a heredoc fed to a shell", "sh <<E\na b\nE", [["sh", "<<"], ["a", "b"]]),
    ("a shell inside a shell", "sh <<E\nbash -c 'a b'\nE",
     [["sh", "<<"], ["bash", "-c", "a b"], ["a", "b"]]),
    ("a heredoc fed to no shell", "cat <<E\na b\nE", [["cat", "<<"]]),
    ("a parse error inside", "bash -c 'a \"b'", [["bash", "-c", 'a "b']]),
    ("a parse error", "a 'b", []),
):
    check(f"commands_run: {name}", shellcmd.commands_run(command), want)
check("commands_run stops at `levels`",
      shellcmd.commands_run("bash -c a", levels=0), [["bash", "-c", "a"]])
check("a longer word is no match", shellcmd.words_in_order("git push-all pre-push", "git", "push"), False)
check("unbalanced quote is a parse error",
      shellcmd.simple_commands('git commit -m "unclosed'), None)
check("a `<<` inside a quoted argument opens no heredoc",
      shellcmd.simple_commands("git commit -m 'fix a << b'\nb=1\ngit push"),
      [["git", "commit", "-m", "fix a << b"], ["b=1"], ["git", "push"]])
# The newline rewrite runs on RAW TEXT, ahead of `shlex`, so it does not know the
# quoting rules. The module docstring states that limit.
check("a newline inside a quoted argument arrives in the token as a semicolon",
      shellcmd.simple_commands("git commit -m 'line1\nline2'"),
      [["git", "commit", "-m", "line1;line2"]])
check("but the command boundaries around it are still right",
      subs("git commit -m 'line1\nline2'\ngit push"), ["commit", "push"])
check("a backslash before a newline joins the lines",
      shellcmd.simple_commands("git push \\\n  --force \\\r\n origin"),
      [["git", "push", "--force", "origin"]])
for name, line in (("an escaped backslash", "echo a\\\\"),
                   ("a backslash ending a comment", "echo a # c:\\")):
    check(f"{name} at the end of a line does not join the next one",
          shellcmd.simple_commands(line + "\ngit push")[-1], ["git", "push"])
# ... EXCEPT when the rewritten token is nothing BUT separator characters.
# The separator test is `set(tok) <= _SHELL_OPS`, so such an argument becomes
# a separator: it vanishes from the argv and splits the command. Documented as
# the third limit, and pinned here because it is the one that does NOT fail
# open -- a caller can see a command the shell would not run.
check("an argument that dequotes to only a newline is eaten as a separator",
      shellcmd.simple_commands("git commit -m 'a' -m '\n' && git push"),
      [["git", "commit", "-m", "a", "-m"], ["git", "push"]])
check("an argument that dequotes to a bare semicolon likewise",
      shellcmd.simple_commands("git commit -m ';' && git push"),
      [["git", "commit", "-m"], ["git", "push"]])
check("a separator-only argument can invent a command (false positive)",
      shellcmd.simple_commands("git commit -m x && echo '\n' git push"),
      [["git", "commit", "-m", "x"], ["echo"], ["git", "push"]])
# ... and it runs the other way too, which an earlier revision of the docstring
# denied. A separator-only VALUE of a `GIT_VALUE_OPTS` global option orphans
# the subcommand, so a real push disappears. Reachability is poor (the path
# must be composed only of `();|&` or a bare newline) and every sibling
# carrying the same `_SHELL_OPS` test is equally blind, but the claim that it
# "cannot hide a command" was false and is now pinned as false.
check("a separator-only -C value orphans the subcommand (hidden command)",
      shellcmd.simple_commands("git commit -m wip && git -C '&' push --force"),
      [["git", "commit", "-m", "wip"], ["git", "-C"],
       ["push", "--force"]])
check("an orphaned subcommand is not classified as a git invocation",
      shellcmd.git_subcommand(["git", "-C"]), None)
check("and its remainder is not either",
      shellcmd.git_subcommand(["push", "--force"]), None)
check("empty input", shellcmd.simple_commands(""), [])

# The token stream the two refusing hooks walk themselves (ai-config#3178):
# operators stay in it as runs, a heredoc body and a comment do not.
check("shell_tokens keeps operator runs",
      shellcmd.shell_tokens("(cd a && make) & git push"),
      ["(", "cd", "a", "&&", "make", ")", "&", "git", "push"])
check("shell_tokens blanks a heredoc and keeps the next command",
      shellcmd.shell_tokens("git commit -F - <<'EOF'\ngit push\nEOF\nls"),
      ["git", "commit", "-F", "-", "<<", ";", "ls"])
check("a blanked heredoc leaves ONE separator, so no `;;` ends a case arm",
      shellcmd.shell_tokens("case x in a) git commit -F - <<EOF\nmsg\nEOF\n"
                            "(cd wt && git push);; esac"),
      ["case", "x", "in", "a", ")", "git", "commit", "-F", "-", "<<", ";(",
       "cd", "wt", "&&", "git", "push", ");;", "esac"])
check("two heredocs on one line still leave one separator",
      shellcmd.shell_tokens("cat <<A > f1 && cat <<B > f2\na\nA\nb\nB\ngit push"),
      ["cat", "<<", ">", "f1", "&&", "cat", "<<", ">", "f2", ";", "git",
       "push"])


def _mutant_tokens(find, replace, command):
    """`shell_tokens(command)` from a copy of the module with one edit.

    The hooks' own mutation harnesses rewrite only the hook file, so the
    preprocessing that moved here gets its reversions here (ai-config#3178).
    """
    path = os.path.join(HERE, "lib", "shellcmd.py")
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    if source.count(find) != 1:
        failures.append(f"mutation anchor not present exactly once: {find!r}")
        return None
    namespace = {"__name__": "shellcmd_mutant"}
    exec(compile(source.replace(find, replace), path, "exec"), namespace)
    return namespace["shell_tokens"](command)


HEREDOC_CASE = "git commit -F - <<'EOF'\ngit push\nEOF\nls"
check("mutation: without heredoc blanking the body's push is a command",
      "push" in (_mutant_tokens("    command = _heredoc_free(command)\n",
                                "", HEREDOC_CASE) or []),
      True)
check("mutation: keeping the terminator's newline reintroduces `;;`",
      ";;" in (_mutant_tokens("min(hit.end() + 1, len(command))", "hit.end()",
                              HEREDOC_CASE) or []),
      True)
# A CRLF terminator closes its heredoc (ai-config#5371).
check("a CRLF heredoc ends at its terminator",
      shellcmd.shell_tokens("cat <<A\r\nx\r\nA\r\nls"), ["cat", "<<", ";", "ls"])
check("a push after a CRLF heredoc is seen",
      subs("cat <<'EOF'\r\nx\r\nEOF\r\ngit push\r\n"), ["push"])
check("a CRLF body line that only starts with the delimiter closes nothing",
      subs("cat <<A\r\nA x\r\ngit push\r\nA\r\n"), [])
check("a bare delimiter line does not close a CRLF heredoc",
      subs("cat <<A\r\nA\ncat <<Z\nA\r\ngit push"), ["push"])
check("a carriage return after a redirect is no part of the delimiter",
      subs("cat <<EOF >f\r\nEOF\r\nit's\nEOF\ngit push"), ["push"])
check("a carriage return under an LF opener closes nothing",
      subs("cat <<EOF\nEOF\r\ngit push\nEOF"), [])
check("adjacent quotes after a quoted `<<` open no heredoc",
      subs("echo 'a <<''b'\ngit push"), ["push"])

# A backslash in an unquoted delimiter is no part of the word (ai-config#3321).
for _open in (r"\EOF", r"E\OF", "'EOF'", '"EOF"', "EOF"):
    check(f"heredoc delimiter {_open}: the body is not a command, what follows is",
          subs(f"cat <<{_open}\ngit commit -m x\nEOF\ngit push"), ["push"])
check("a backslash inside a quoted delimiter is part of the word",
      subs("cat <<'\\EOF'\nEOF\ngit commit\n\\EOF\ngit push"), ["push"])
for _cmd in (r"git commit -m 'fix <<'\''EOF'\'' x' && git push",
             r"git commit -m 'use <<EOF'\''s body' && git push",
             r"git commit -m 'a <<b\' && git push"):
    check(f"a `<<` in a message hides no push: {_cmd}",
          subs(_cmd), ["commit", "push"])
check("a quoted `<<` does not open a heredoc that hides a later push",
      subs("git commit -m 'a << b' && git push -o 'c'\nls"), ["commit", "push"])

# Which `<<` opens a heredoc depends on the quoting around it (ai-config#7314).
# In each text only the last line's push runs, which `bash` confirms.
BODY = "\nit's \"one\ngit commit\nEOF"
for _text in (
        "x 'a <<EOF'", 'x "a\nb << c\nd"', "x $'a\\' <<EOF'", 'x "\\" <<EOF"',
        "x $((1<<2))", 'x "$((1<<2))"', "(( y = ((1+2)*3) << 1 ))", "(( y = 1 +\n 1<<2 ))", "((x)# don't\nx <<EOF" + BODY + "\n# don't\n)", "x # it's <<EOF",
        "x `true # it's <<EOF`", "x ${y:-'<<EOF'}", 'x ${y:-"a}b <<EOF"}', "x ${y:-a #b} '<<EOF'", 'x "${y:-<<EOF}"', "x ${y:-<<EOF}",
        "x $(echo a)#b '<<EOF'", "x <<<EOF", "[[ a =~ ^(a|b)$ ]] && x '<<EOF'",
        "x <<EOF # it's <<A" + BODY, 'x <<EOF "two\nlines"' + BODY, "x <<EOF \\\n  y" + BODY,
        'x -m "$(cat <<\'EOF\'' + BODY + '\n)"', 'x "`cat <<EOF' + BODY + '\n`"',
        'x "$( (x); cat <<EOF' + BODY + '\n)"', "x <(cat <<EOF" + BODY + "\n)", "x ${#y} $# <<EOF" + BODY, "x \\' <<EOF" + BODY,
        "case a in a) x <<EOF" + BODY + "\n;; esac",
        # Where a word starts, and so whether a `#` opens a comment there.
        *(_word + "# don't\nx <<EOF" + BODY + "\n# don't"
          for _word in ("x\n", "x;", "(x)", "((y=1))", "x \\\n", "f()\n{ x; }\n")),
        *(_word + "#1 <<EOF\nsay <<X" + BODY
          for _word in ("x a\\ ", "x `echo`", "x $(echo)", "x $((1))", "x <(echo)", "x ''", "x a\\\n")),
        "x `# it's`; x $(# it's\n) <<EOF" + BODY,
        "(# don't\nx <<EOF" + BODY + "\n# don't\n)",
        "case a in a)# don't\nx;; esac; x <<EOF" + BODY + "\n# don't",
        # A `$` that opens no `$'...'`.
        "x \\$'a\\' <<EOF" + BODY + "\n# don't", "x $$'a\\' <<EOF" + BODY + "\n# don't"):
    check(f"the push after {_text!r} is the only git command", subs(_text + "\ngit push"), ["push"])
    check(f"{_text!r} is read without the fallback", shellcmd._live_heredocs(_text) is not None, True)
check("a long run of open brackets is not read as arithmetic", shellcmd._arithmetic_end("(" * 11 + ")" * 11, 0), None)
check("a `case` in a quoted `$(...)` is left to the fallback",
      subs('x "$(case a in a) cat <<EOF' + BODY + '\n;; esac)"\ngit push'), ["push"])
check("an opener line that holds a quoted newline is given from its last physical line",
      list(shellcmd._heredocs_by_line('x "a\nb" <<E && y "c\nd"\nbody\nE\nz <<F')), [('b" <<E && y "c\nd"', ["body\n"])])
for _quote in "'\"":
    check(f"text with an open {_quote} is read with every `<<` as a heredoc",
          shellcmd._heredoc_free(f"cat <<A {_quote}b <<C\nx\nA\nC\nls"), f"cat  <<  {_quote}b  << \nls")

# A comment inside backticks ends at the closing backtick (ai-config#6334).
check("a push after a backtick comment is seen",
      subs("echo `echo #x`; git push"), ["push"])
check("a comment opening the backticks ends there too",
      subs("`#x`; git push"), ["push"])
check("an apostrophe in a backtick comment opens no quote",
      subs("echo `true # don't`; git push"), ["push"])
check("a `#` inside a word that holds backticks is no comment",
      subs("echo `x`#y; git push"), ["push"])
check("a comment outside the backticks still runs to the newline",
      subs("echo `x` # a `b`; git push\nls"), [])

# A `#` in an unquoted `${...}` starts no comment (ai-config#7314).
for _text in ("x=${y%% #*}", "echo ${y// #/}", "echo ${y:- # }", "x=${a%% ${b} #*}", "echo ${y%%)} ${y%% #*}",
              "echo ${y%%(} ${y%% #*}", "echo ${y:-$(echo a)} ${y%% #*}", "echo ${y%% #$z\"b\"\\}}",
              "echo `echo ${y%% #*}`", "echo $(echo ${y%% #*})", "echo ${y%% #'}'*}",
              "echo ${#y} ${y#a}"):
    check(f"a push after {_text!r} is seen", subs(_text + "; git push"), ["push"])
    check(f"a comment after {_text!r} is one", subs(_text + " # a; git push\nls"), [])
check("a comment in a substitution in an expansion is one",
      subs("echo ${y:-$(echo a # it's\n)}; git push"), ["push"])
check("and so is one in backticks there",
      subs("echo ${y:-`echo a # it's`}; git push"), ["push"])
check("`$$` before a brace is the process id, so a comment can follow",
      subs("echo $${y # } it's\ngit push"), ["push"])
check("an escaped backslash before one changes nothing", subs(r"echo \\${y%% #*}; git push"), ["push"])
check("bash 5.3 runs what is in `${ ...; }`, so a comment can follow",
      subs("x=${ echo a # } it's\n git push; }"), ["push"])
check("and so can one in such a form inside another expansion",
      subs("x=${y:-${ : # }} it's\n git push; }}"), ["push"])
for _inner in ("$(case a in a) : b;; esac # it's\n)", "<(: a # it's\n)", "`: a # it's`", "$(: $(: b) # it's\n)",
               "<(: # } it's\n)", "\"`: # \" } it's`\"", "${z:-`: # }} it's`}"):
    check(f"a comment in {_inner!r} in an expansion opens no quote", subs("x=${y:-" + _inner + "}\ngit push"), ["push"])
check("nor does one after a `case` pattern name a command",
      subs("x=${y:-$(case a in\na) : b ;; # git push\nesac)}"), [])
# A match that fails must not try each way to split a name (it took about 10 s).
_start = time.process_time()
check("a long expansion that is not plain is no match",
      [bool(shellcmd.RX_PLAIN_EXPANSION.match("${x:-" + _part * 26 + "$(:)}")) for _part in ("$aa", "${bb}", "'c'", '"d"', "# e")],
      [False] * 5)
check("and the answer comes fast", time.process_time() - _start < 2, True)
# The merge guard loads no shared code for this, so it keeps a copy of the pattern.
_guard = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks", "no-unauthorized-merge.py")
with open(_guard, encoding="utf-8") as _file:
    check("the merge guard's copy of the pattern is the same", shellcmd.RX_PLAIN_EXPANSION.pattern in _file.read(), True)
check("a `}` that closes no expansion changes nothing",
      subs("{ ls; } # a; git push\nls"), [])

check("shell_tokens drops a comment",
      shellcmd.shell_tokens("git status # git push\nls"),
      ["git", "status", ";", "ls"])
check("shell_tokens is None on a parse error",
      shellcmd.shell_tokens("echo 'unclosed"), None)
check("is_operator_token on a run",
      [shellcmd.is_operator_token(t) for t in (")&&(", ";", "<<", "", "a")],
      [True, True, False, False, False])

# ------------------------------------------------------------- heredocs
#
# The substitution `" << "` rather than `"<<"` is the load-bearing detail, and
# it is the one every in-tree copy of this splitter still gets wrong. A bare
# `<<` fuses with the newline-derived `;` into a single `<<;` token whose
# character set is not a subset of the separator class, so the separator is
# swallowed and the NEXT command is absorbed into the previous argv. Each case
# below reads as one command under that defect.
check("heredoc body is blanked and the following command survives",
      subs("git commit -F - <<'EOF'\nsee git push\nEOF\ngit push"),
      ["commit", "push"])
check("heredoc then &&",
      subs("git commit -F - <<'EOF'\nmsg\nEOF\n&& git push"),
      ["commit", "push"])
check("unquoted heredoc tag",
      subs("cat <<EOF > /tmp/b\ngit push\nEOF\ngit commit -m x"), ["commit"])
check("<<- tab-indented terminator",
      subs("cat <<-EOF > /tmp/b\ngit push\n\tEOF\ngit commit -m x"),
      ["commit"])
check("a heredoc body's git commands are not command positions",
      subs("cat > /tmp/b <<'EOF'\ngit commit -m x\ngit push\nEOF"), [])

# ONE LINE, TWO HEREDOCS. The shell queues the bodies and reads them back to
# back after the newline, in opener order. Scanning only the first opener and
# emitting the rest of the line verbatim left the second body live, so its
# text was parsed as commands.
check("a second heredoc opened on the same line is also blanked",
      subs("cat <<A > f1 && cat <<B > f2\nbodyA\nA\ngit commit -m x\nB\n"), [])
check("and a git command inside that second body is not a command",
      subs("git commit -m x <<A && git push <<B\na\nA\ngit commit -m y\nB\n"),
      ["commit", "push"])
# THE SAME-LINE BOUND, which is the other half of the loop and fails the other
# way. Collecting delimiters past the opener's own line makes a LATER,
# unrelated heredoc's delimiter queue behind this one, so the first body is
# closed at the wrong terminator and its text goes live. Adversarial review
# found this unpinned: dropping `m.start() < scan_end` left the whole suite
# green while `cat <<A\ngit commit -m x\nA\ncat <<B\nbodyB\nB\n` started
# reporting a commit --- the same false DENY the case above rules out, reached
# from the opposite direction.
check("two heredocs on SEPARATE lines keep their own bodies",
      subs("cat <<A\ngit commit -m x\nA\ncat <<B\nbodyB\nB\n"), [])

# A HERE-STRING carries no body. Matching its second and third `<` as an
# opener blanked everything after it, so a chain written below one was erased
# and the guard went silent -- a false negative, the direction that ships a
# broken push.
check("a here-string is not a heredoc opener",
      subs("cat <<< word\ngit commit -m x\ngit push"), ["commit", "push"])
check("a here-string on a git command likewise",
      subs("git hash-object -w --stdin <<< text\ngit push"), ["hash-object", "push"])

# CRLF LINE ENDINGS (ai-config#5371). Bash keeps the CR as part of the delimiter
# word, so a command that is CRLF throughout closes its heredoc and RUNS what
# follows. Expecting a bare `A` blanked everything after the opener, and every
# guard on this module went silent. Each expectation was read off bash itself.
check("a CRLF heredoc closes, and the next command is seen",
      shellcmd.shell_tokens("cat <<A\r\nx\r\nA\r\ngit push --force"),
      ["cat", "<<", ";", "git", "push", "--force"])
check("a CRLF heredoc with a quoted delimiter closes too",
      shellcmd.shell_tokens("cat <<'A'\r\nx\r\nA\r\ngit push --force"),
      ["cat", "<<", ";", "git", "push", "--force"])
check("a CRLF heredoc's body is still blanked",
      shellcmd.shell_tokens("cat <<A\r\ngit push\r\nA\r\nls"),
      ["cat", "<<", ";", "ls"])
check("a CR on the terminator line alone does not close, as in bash",
      shellcmd.shell_tokens("cat <<A\nx\nA\r\ngit push"), ["cat", "<<", ";"])
check("a CR after a later word is not part of the delimiter",
      shellcmd.shell_tokens("cat <<A && ls\r\nx\r\nA\ngit push"),
      ["cat", "<<", "&&", "ls", ";", "git", "push"])
check("mutation: a delimiter without its CR hides the command after it",
      "push" in (_mutant_tokens("(opener) + opener.group(4)", "(opener)",
                                "cat <<A\r\nx\r\nA\r\ngit push") or []),
      False)

# ORDERING: heredoc blanking must run BEFORE the backslash-continuation join.
# A heredoc body is literal text and a backslash in it continues nothing, but
# joining first lets a body line ending in `\` eat its own terminator -- after
# which the heredoc never closes and its body tokens leak out as commands.
# Measured under the wrong order this returns three argv lists, the middle one
# being body text (`['body', 'EOF']`), rather than two.
check("a body line ending in a backslash does not leak body tokens",
      shellcmd.simple_commands(
          "git commit -F - <<'EOF'\nbody \\\nEOF\ngit push"),
      [["git", "commit", "-F", "-", "<<"], ["git", "push"]])
check("that case still finds exactly the two git commands",
      subs("git commit -F - <<'EOF'\nbody \\\nEOF\ngit push"),
      ["commit", "push"])

# ------------------------------------------------------------- quoting

check("a quoted git command is one token, not a command",
      subs('git commit -m "then git push"'), ["commit"])
check("single-quoted likewise",
      subs("git commit -m 'then git push'"), ["commit"])
check("echo of both commands",
      subs("echo 'git commit -m x; git push'"), [])
check("a multi-line quoted body",
      subs('gh issue comment 1 -b "run git commit\nthen git push"'), [])

# ------------------------------------------------------- strip_env / wrappers
#
# Every spelling here is one `hooks/no-push-without-self-review.py` resolves.
# A disagreement between the two is a call that guard denies while a guard
# built on this module stays silent.

def prog(command):
    cmds = shellcmd.simple_commands(command) or []
    return [shellcmd.strip_env(argv)[1][:2] for argv in cmds]


check("env assignment prefix", subs("GIT_PAGER=cat git push"), ["push"])
check("absolute path to git", subs("/usr/bin/git push"), ["push"])
check("unexpanded $GIT", subs("$GIT push"), ["push"])
check("unexpanded ${GIT}", subs("${GIT} push"), ["push"])
check("timeout wrapper", subs("timeout 60 git push"), ["push"])
check("a wrapper named by its path", subs("/usr/bin/timeout 60 git push"), ["push"])
check("two wrappers named by path", subs("/usr/bin/sudo -u me /usr/bin/env A=1 git push"), ["push"])
check("a path that only ends like a wrapper", subs("/opt/my-timeout 60 git push"), [])
check("sudo with its own options", subs("sudo -u me -H git push"), ["push"])
check("env wrapper", subs("env git commit -m x"), ["commit"])
check("nice and ionice", subs("nice -n 10 git push"), ["push"])
check("brace group", subs("{ git commit -m x; }"), ["commit"])
check("loop body keyword", subs("for i in 1 2; do git push; done"), ["push"])
check("a wrapper running something else is left alone",
      subs("timeout 60 sleep 5"), [])
check("a wrapper whose git is beyond the window is not claimed",
      subs("sudo -a -b -c -d -e -f -g git push"), [])

# `export` RUNS NOTHING. It is a builtin whose arguments are names and
# assignments, so this exports `FOO`, `git` and `push` and invokes no git ---
# confirmed against bash, which produced no git output. Peeling the word as
# though it were a wrapper resolved the command to `git push` and refused a
# call that never happens.
check("export is a stop, not a wrapper", subs("export FOO=1 git push"), [])
check("a real env prefix on the same line is unaffected",
      subs("FOO=1 git push"), ["push"])
check("and a separate export statement leaves the git command alone",
      subs("export FOO=1; git push"), ["push"])

# ------------------------------------------------------ git_subcommand shape

check("global -C is skipped",
      shellcmd.git_subcommand(["git", "-C", "/r", "commit", "-m", "x"])[0],
      "commit")
check("inline --git-dir= is skipped",
      shellcmd.git_subcommand(["git", "--git-dir=/r/.git", "push"])[0], "push")
check("bare git is not a subcommand",
      shellcmd.git_subcommand(["git"]), None)
check("global options only is not a subcommand",
      shellcmd.git_subcommand(["git", "-C", "/r"]), None)
# Another program, or a redirection, between the wrapper and git hides no push.
for _argv in ("nohup setsid git push", "sudo flock /tmp/l git push",
              "nohup > /tmp/log git push", "timeout 60 2>/dev/null git push",
              # Runs `mycommand`; read as a push on purpose (ai-config#3321).
              "nice mycommand git push"):
    check(f"`{_argv}` is read as a push", subs(_argv), ["push"])
for _argv in ("sudo -u me -H git push", "timeout 60 git push",
              "timeout -s KILL 1m git push", "timeout infinity git push",
              "nice -n 5 git push", "env -i git push", "sudo -H FOO=1 git push",
              "sudo -u me env FOO=1 git push", "sudo timeout infinity git push",
              "timeout $T git push", "nice -5 git push", "env -u X git push",
              "stdbuf -oL git push", "ionice -c 3 nice git push"):
    check(f"`{_argv}` is a push",
          (shellcmd.git_subcommand(_argv.split()) or [None])[0], "push")
# `gh` and `glab` are found behind the same wrappers (ai-config#7314).
for _argv in ("/usr/bin/gh pr merge 1", "timeout 60 gh pr merge 1", "sudo -u me gh pr merge 1",
              "env -i gh pr merge 1", "nice -n 5 /opt/bin/gh pr merge 1"):
    check(f"`{_argv}` runs gh", shellcmd.strip_env(_argv.split())[1], ["gh", "pr", "merge", "1"])
check("glab behind a wrapper", shellcmd.strip_env(["sudo", "glab", "mr", "merge"])[1], ["glab", "mr", "merge"])
for _argv in ("-u git git push", "-Hu git -n git push", "--user gh git push", "env -C /x/git git push",
              "env --chdir=/x/git git push", "flock /x/git git push", "A=/x/git git push", "-n git push gh",
              "-n git --git-dir=/x/git push"):
    check(f"`sudo {_argv}` is a push", (shellcmd.git_subcommand(["sudo", *_argv.split()]) or [None])[0], "push")
for _argv in ("pkill gh", "rm -r /srv/gh /srv/x"):
    check(f"`sudo {_argv}` runs no gh", shellcmd.strip_env(["sudo", *_argv.split()])[1], _argv.split())
for _option in ("-ug", "-uC", "-nug", "-ugit"):
    check(f"strip_env: {_option} holds its own value",
          shellcmd.strip_env(["sudo", _option, "gh", "pr", "view"])[1], ["gh", "pr", "view"])
for _argv in ("git add git", "gh repo view git", "git commit gh"):
    check(f"a program's name among the arguments of `{_argv}` is no second program",
          shellcmd.strip_env(["sudo", *_argv.split()])[1], _argv.split())
check("a `<<` that opens no heredoc is listed, and one in a body is not",
      shellcmd.text_heredoc_openers("x 'a <<A' <<B $((1<<2))\nc <<C\nB\n# <<D"), frozenset({5, 18, 34}))
check("no `<<` is listed when a quote stays open", shellcmd.text_heredoc_openers("x '<<A' 'b"), frozenset())
check("a non-git command", shellcmd.git_subcommand(["echo", "git", "push"]),
      None)
# The reason the subcommand is returned verbatim for an `==` comparison:
# `no-unshipped-commit.py` measured a `git\s+commit\b` scan matching both of
# these, because a word boundary sits between `commit` and `-`.
check("commit-tree is its own subcommand",
      shellcmd.git_subcommand(["git", "commit-tree"])[0], "commit-tree")
check("commit-graph is its own subcommand",
      shellcmd.git_subcommand(["git", "commit-graph", "write"])[0],
      "commit-graph")
check("rest is everything after the subcommand",
      shellcmd.git_subcommand(["git", "push", "-u", "origin", "b"])[1],
      ["-u", "origin", "b"])

# ------------------------------------------------------------- env_value

check("plain assignment", shellcmd.env_value(["FOO=1"], "FOO"), "1")
check("absent name", shellcmd.env_value(["BAR=1"], "FOO"), None)
check("empty value is not None",
      shellcmd.env_value(["FOO="], "FOO"), "")
check("the last assignment wins",
      shellcmd.env_value(["FOO=1", "FOO=2"], "FOO"), "2")
check("a name that merely contains the key does not match",
      shellcmd.env_value(["MYFOO=1"], "FOO"), None)
# `export FOO=1` reaches shlex as TWO tokens -- never one -- and the earlier
# reading, that `strip_env` should consume both and carry on to the program
# after them, was wrong about the shell. `export` is a builtin taking names
# and assignments, so nothing after it on that simple command is a program;
# these three cases used to assert `["git", "push"]` and a recorded `FOO=1`,
# which is what made the guard refuse a push that never happens.
check("export yields no program at all",
      shellcmd.strip_env(["export", "FOO=1", "git", "push"])[1], [])
check("and records no assignment, since none takes effect here",
      shellcmd.env_value(shellcmd.strip_env(
          ["export", "FOO=1", "git", "push"])[0], "FOO"), None)
check("the same through a real shlex round trip",
      shellcmd.strip_env(
          (shellcmd.simple_commands("export FOO=1 git push") or [[]])[0])[1],
      [])
check("export of a bare name likewise",
      shellcmd.strip_env(["export", "PATH"])[1], [])
# The spelling that DOES carry a value into a git invocation, kept beside the
# rejected one so the pair reads as a distinction rather than a blanket ban.
check("a bare assignment prefix still resolves to git",
      shellcmd.strip_env(["FOO=1", "git", "push"])[1], ["git", "push"])
check("and still records its value",
      shellcmd.env_value(shellcmd.strip_env(["FOO=1", "git", "push"])[0],
                         "FOO"), "1")

# ------------------------------------------------- resolve_cd_target
#
# A CALLER MUST BE ABLE TO TELL "MOVED SOMEWHERE I CANNOT NAME" FROM
# "DID NOT MOVE". `hooks/no-unshipped-commit.py` attributes a commit to the
# directory the shell stands in, so reading `cd -` as "unchanged" leaves a
# dormant worktree the session merely visited standing as the answer --- the
# false block ai-config#2422 reports. Each indeterminate spelling is pinned
# here rather than left to that hook's own suite.

check("an absolute target is the new directory",
      shellcmd.resolve_cd_target(["cd", "/srv/repo"], "/home/me"), os.path.normpath("/srv/repo"))
check("a relative target resolves against where the shell stood",
      shellcmd.resolve_cd_target(["cd", "hooks"], "/srv/repo"), os.path.normpath("/srv/repo/hooks"))
check("`cd -` is indeterminate, not unchanged",
      shellcmd.resolve_cd_target(["cd", "-"], "/srv/repo"), None)
check("`popd` is indeterminate without a simulated stack",
      shellcmd.resolve_cd_target(["popd"], "/srv/repo"), None)
check("`popd -n` moves nothing",
      shellcmd.resolve_cd_target(["popd", "-n"], "/srv/repo"), "/srv/repo")
check("bare `cd` goes home rather than staying put",
      shellcmd.resolve_cd_target(["cd"], "/srv/repo"), os.path.expanduser("~"))
check("`pushd <dir>` moves like `cd`",
      shellcmd.resolve_cd_target(["pushd", "/srv/other"], "/srv/repo"), os.path.normpath("/srv/other"))
check("an unexpanded variable target is indeterminate",
      shellcmd.resolve_cd_target(["cd", "$WT"], "/srv/repo"), None)

# ------------------------------------------------- move_dir and walk_dirs
#
# WHERE DOES EACH COMMAND RUN? A hook that runs git on the user's behalf must
# run it where the intercepted command would, not where the hook process
# happens to stand (ai-config#1731). `walk_dirs` is the one walk every such
# hook calls; these pin its subshell and unknown-directory rules.

check("move_dir: a relative move from an unknown directory stays unknown",
      shellcmd.move_dir(["cd", "sub"], None), None)
check("move_dir: an absolute move from an unknown directory is named",
      shellcmd.move_dir(["cd", "/srv/repo"], None), os.path.normpath("/srv/repo"))


def _dirs(command, start=""):
    """[(first word, directory it runs in)] for each command in `command`."""
    cmds = shellcmd.simple_commands_with_scope(command)
    return [(rest[0] if rest else "", cur)
            for _argv, _env, rest, cur in shellcmd.walk_dirs(cmds, start)]


check("walk_dirs: a `cd` moves the commands after it",
      _dirs("cd sub && git add ."), [("cd", ""), ("git", "sub")])
check("walk_dirs: a `cd` inside a subshell never reaches the parent",
      _dirs("(cd sub && ls) && git add ."),
      [("cd", ""), ("ls", "sub"), ("git", "")])
check("walk_dirs: an unnamed target leaves the directory unknown",
      _dirs('cd "$X" && git add -A'), [("cd", ""), ("git", None)])
check("walk_dirs: an env prefix is stripped before reading `cd`",
      _dirs("FOO=1 cd /srv/repo && git status"),
      [("cd", ""), ("git", os.path.normpath("/srv/repo"))])
check("walk_dirs: ignore_cd keeps every command in the start directory",
      [cur for *_x, cur in shellcmd.walk_dirs(
          shellcmd.simple_commands_with_scope("cd sub | cat; git add ."),
          "", ignore_cd=True)],
      ["", "", ""])
check("walk_dirs: a skipped command is neither yielded nor moves",
      [(rest[0], cur) for _a, _e, rest, cur in shellcmd.walk_dirs(
          shellcmd.simple_commands_with_scope("env -C /x cd /y; git add ."),
          "", skip=lambda argv: argv[0] == "env")],
      [("git", "")])
check("unreachable_cd: a `cd` in a pipeline stage never moves the shell",
      shellcmd.unreachable_cd("cd sub | cat; git add ."), True)
check("unreachable_cd: a backgrounded `cd` never moves the shell",
      shellcmd.unreachable_cd("cd sub & git add ."), True)
check("unreachable_cd: `cd x && cmd` does move the shell",
      shellcmd.unreachable_cd("cd sub && git add ."), False)
check("unreachable_cd: a quoted `| cat` is not a pipeline",
      shellcmd.unreachable_cd("cd sub && echo 'a | b'"), False)

# ------------------------------------------------- subshell nesting depth
#
# `simple_commands` FLATTENS `( ... )`, which is right for a caller asking
# which programs ran and wrong for one modelling the shell's own state: a
# `cd` inside a subshell moves that subshell and dies with it, so the parent
# never left. `(cd /other && git status)` is the routine way to read another
# checkout without leaving your own.
check("a subshell cd is flattened away by simple_commands",
      shellcmd.simple_commands("(cd /a && git status)"),
      [["cd", "/a"], ["git", "status"]])
check("the scope-aware split keeps the nesting",
      shellcmd.simple_commands_with_scope("(cd /a && git status)"),
      [((0, 1), ["cd", "/a"]), ((0, 1), ["git", "status"])])
check("a cd outside the parens stays in the caller's shell",
      shellcmd.simple_commands_with_scope("cd /r && (cd /a && ls) && git commit"),
      [((0,), ["cd", "/r"]), ((0, 1), ["cd", "/a"]), ((0, 1), ["ls"]),
       ((0,), ["git", "commit"])])
# ai-config#7995: a parenthesis counts beside a `<` or `>` too.
check("a process substitution is a subshell of its own",
      shellcmd.simple_commands_with_scope("(cat <(cd /b); cd /a); git push"),
      [((0, 1), ["cat", "<"]), ((0, 1, 2), ["cd", "/b"]), ((0, 1), ["cd", "/a"]), ((0,), ["git", "push"])])
check("a redirected subshell closes",
      shellcmd.simple_commands_with_scope("(cd /a)>&2; git push"),
      [((0, 1), ["cd", "/a"]), ((0,), [">&", "2"]), ((0,), ["git", "push"])])
for tail in (")&>f", ")&>>f", ")\n&>f"):
    check(f"`{tail!r}` closes its subshell too",
          shellcmd.simple_commands_with_scope(f"(cd /a{tail}; git push")[-1], ((0,), ["git", "push"]))
check("`&&` after a parenthesis stays whole", shellcmd.shell_tokens("(a)&&b"), ["(", "a", ")&&", "b"])
check("quoted operators split no word",
      shellcmd.simple_commands_with_scope("git commit -m '>&)' y; (echo ')>'; ls)")[1:],
      [((0, 1), ["echo", ")>"]), ((0, 1), ["ls"])])
check("a redirection stays one token", shellcmd.shell_tokens("a 2>&1 &>b <<<c >|d"),
      ["a", "2", ">&", "1", "&>", "b", "<<<", "c", ">|", "d"])
# `{ ... }` runs in the CURRENT shell, so a `cd` inside one does move the
# caller and must not be counted as nesting.
check("brace grouping is not subshell nesting",
      shellcmd.simple_commands_with_scope("f() { cd /a; }"),
      [((0,), ["f"]), ((0,), ["{", "cd", "/a"]), ((0,), ["}"])])
# A DEPTH IS NOT AN IDENTITY. Two sibling subshells sit at the same depth and
# share none of their state, so a caller carrying a per-level directory needs
# the scope-aware split to tell them apart --- `(cd /a) && (git commit` reads
# as `(cd /a && git commit` from the depths alone.
check("sibling subshells get distinct scopes",
      shellcmd.simple_commands_with_scope("(cd /a) && (git commit)"),
      [((0, 1), ["cd", "/a"]), ((0, 2), ["git", "commit"])])
check("one subshell keeps one scope throughout",
      shellcmd.simple_commands_with_scope("(cd /a && git commit)"),
      [((0, 1), ["cd", "/a"]), ((0, 1), ["git", "commit"])])
# `shlex` emits `)&&(` as ONE separator token, whose net paren count is zero
# --- so only the ordered per-character read opens a fresh scope on the far
# side of it.
check("a close-and-open in one token still opens a new scope",
      shellcmd.simple_commands_with_scope("(cd /a)&&(git commit)"),
      [((0, 1), ["cd", "/a"]), ((0, 2), ["git", "commit"])])
check("nesting is a scope path, and the depth is its length",
      shellcmd.simple_commands_with_scope("(cd /a && (cd /b; ls)); cd /c"),
      [((0, 1), ["cd", "/a"]), ((0, 1, 2), ["cd", "/b"]),
       ((0, 1, 2), ["ls"]), ((0,), ["cd", "/c"])])
check("a parse error is None on the scope-aware split too",
      shellcmd.simple_commands_with_scope("git commit -m \'unclosed"), None)

# ------------------------------------------- interpreter descent (#1973)
#
# A hook that compares exact tokens is bypassed outright by an interpreter
# wrapper: `shlex` collapses the embedded command into ONE opaque token, so
# `argv[0]` is the interpreter and every head-token comparison fails. Measured
# on `main`: `git push --force origin main` denies and
# `sh -c "git push --force origin main"` is silently allowed.
#
# The command itself is always first, so a caller can take `[0]` for the
# unchanged outer analysis and treat the rest as additional.
check("the command itself comes back even with nothing nested",
      shellcmd.shell_c_expansions("git push --force origin main"),
      ["git push --force origin main"])
check("a shell's -c argument is a nested command line",
      descends_to('sh -c "git push --force origin main"',
                  "git push --force origin main"), True)
# Only a SHELL's `-c` takes a command line. `python -c` takes Python SOURCE,
# where `git push` is a syntax error rather than a push, so descending into it
# would invent a command nobody ran.
check("a python -c argument is source, not a command line",
      shellcmd.shell_c_expansions('python3 -c "git push --force origin main"'),
      ['python3 -c "git push --force origin main"'])
# WIDER than the reference implementation in hooks/no-empty-promise.py, whose
# `-[a-z]*c` anchors the `c` last and so reads `-ec` and misses `-cx`. Short
# options cluster in any order and `bash -cx 'git push'` really pushes.
check("a -c inside a short-flag cluster still hands over a command line",
      descends_to('bash -cx "git push --force origin main"',
                  "git push --force origin main"), True)
check("assignments and wrappers before the shell do not hide it",
      descends_to('env FOO=1 /bin/bash -c "git push origin main"',
                  "git push origin main"), True)
check("descent is recursive and terminates",
      shellcmd.shell_c_expansions('bash -c "bash -c ' + chr(92) + '"git push' + chr(92) + '""'),
      ['bash -c "bash -c ' + chr(92) + '"git push' + chr(92) + '""',
       'bash -c "git push"', "git push"])
# `-c` must be a FLAG TOKEN, not text that merely contains one, or quoting the
# construct in prose would descend into it.
check("quoted prose naming the construct is not descended into",
      shellcmd.shell_c_expansions('echo "sh -c stuff"'), ['echo "sh -c stuff"'])
check("a -c with no operand yields nothing extra",
      shellcmd.shell_c_expansions("sh -c"), ["sh -c"])
# An unparseable piece yields no children and does not discard what was
# already found -- the outer command is still returned.
check("an unbalanced quote does not lose the outer command",
      shellcmd.shell_c_expansions("git commit -m 'unclosed"),
      ["git commit -m 'unclosed"])
# The cap must BITE for the check to mean anything. The first version used
# `"git push"`, which has no nested shell at all, so it returned one piece for
# every max_depth and passed with the bound deleted outright -- a case that
# cannot fail, which is the standard this repo applies to its own tests.
_BS = chr(92)
_Q = chr(34)
_THREE_DEEP = ('bash -c ' + _Q + 'bash -c ' + _BS + _Q + 'bash -c '
               + _BS + _BS + _BS + _Q + 'git push' + _BS + _BS + _BS + _Q
               + _BS + _Q + _Q)
check("depth 1 stops after the first nested command line",
      len(shellcmd.shell_c_expansions(_THREE_DEEP, max_depth=1)), 2)
check("depth 2 reaches the second",
      len(shellcmd.shell_c_expansions(_THREE_DEEP, max_depth=2)), 3)
check("depth 3 reaches all of them",
      len(shellcmd.shell_c_expansions(_THREE_DEEP, max_depth=3)), 4)

# ai-config#1973 review. After `-c`, bash keeps parsing options and takes the
# first non-option OPERAND, so the command string is not necessarily adjacent.
# Each of these really runs the command -- verified directly under bash.
# Three rounds of review found three separate holes in a model of bash's
# option grammar, so there is no model any more: every token after a `-c`-shaped
# flag is a candidate. Both positions of each spelling are covered here.
for _flags, _label in (("-c -x", "a flag after -c"),
                       ("-c --", "an end-of-options marker after -c"),
                       ("-o pipefail -c", "an option VALUE before -c"),
                       ("--rcfile /dev/null -c", "a long option with a value"),
                       ("-O extglob -c", "a shopt option with a value"),
                       ("-eo pipefail -c", "a cluster plus a valued option"),
                       ("+x -c", "a `+`-prefixed set option before -c"),
                       ("-c -o pipefail", "a valued option AFTER -c"),
                       ("-c -O extglob", "a valued shopt option AFTER -c"),
                       ("-c +x", "a `+`-prefixed option AFTER -c")):
    check("the -c operand is found past " + _label,
          descends_to('bash ' + _flags + ' ' + _Q + 'git push' + _Q, "git push"),
          True)

# The PROGRAM is resolved first, and nothing else is considered unless it is a
# shell. A walk-back from the `-c` to the nearest non-flag token returned `sh`
# for the first of these and produced a hard refusal on a command that runs
# nothing.
check("a -c belonging to no command word is not followed",
      shellcmd.shell_c_expansions('echo sh -c ' + _Q + 'git push' + _Q),
      ['echo sh -c ' + _Q + 'git push' + _Q])
check("a -c argument of a non-shell program is not followed",
      shellcmd.shell_c_expansions('printf %s sh -c ' + _Q + 'git push' + _Q),
      ['printf %s sh -c ' + _Q + 'git push' + _Q])
# `-C` is noclobber, which takes no command. Matching the flag
# case-insensitively refused `bash -C <file>`, which runs a FILE by that name.
check("-C is noclobber, not a command flag",
      shellcmd.shell_c_expansions('bash -C ' + _Q + 'git push' + _Q),
      ['bash -C ' + _Q + 'git push' + _Q])

# A bypass guard's coverage is decided by its weakest spelling.
for _shell in ("ash", "mksh", "pdksh", "/bin/bash-5.2", "busybox ash"):
    check(_shell + " takes -c identically",
          descends_to(_shell + ' -c ' + _Q + 'git push' + _Q, "git push"), True)

check("a wrapper with its own argument does not hide the shell",
      descends_to('timeout 5 bash -c ' + _Q + 'git push' + _Q, "git push"), True)
check("command_program resolves past assignments and wrappers",
      shellcmd.command_program(["env", "FOO=1", "/bin/bash", "-c", "git push"]), 2)
check("command_program stops at a non-shell head",
      shellcmd.command_program(["echo", "sh", "-c", "git push"]), 0)

# An ENV ASSIGNMENT before the program, with no wrapper to compensate. The
# existing `env FOO=1 /bin/bash -c` case does NOT cover this branch: the
# wrapper look-ahead finds the shell anyway when `env` precedes the
# assignment. Reverting the assignment branch leaves that case green and
# silences the guard on this one (ai-config#1973 review, round 2 finding 4).
check("a bare assignment before the shell does not hide it",
      descends_to('FOO=1 bash -c ' + _Q + 'git push' + _Q, "git push"), True)
check("setsid is skippable",
      descends_to('setsid bash -c ' + _Q + 'git push' + _Q, "git push"), True)
# A wrapper and a shell may BOTH be path-qualified. The membership test used to
# be an exact string while SHELL_PROGRAM allowed a path prefix.
for _wrapper in ("/usr/bin/env", "/usr/bin/nice -n 5", "/bin/nohup"):
    check(_wrapper + " does not hide the shell",
          descends_to(_wrapper + ' bash -c ' + _Q + 'git push' + _Q, "git push"), True)
# The scan must stop at the SCRIPT OPERAND, but not at an option's VALUE.
# ACCEPTED OVER-DETECTION. `bash script.sh -c "<cmd>"` hands `-c "<cmd>"` to
# the script's own argv and runs no `<cmd>`; the descent scans it anyway.
check("a script operand is scanned too, and costs only a scan",
      descends_to('bash script.sh -c ' + _Q + 'git push' + _Q, "git push"), True)
check("an option value does not stop the scan",
      descends_to('bash --rcfile /dev/null -c ' + _Q + 'git push' + _Q, "git push"), True)
check("a cluster ending in a value-taking letter does not stop the scan",
      descends_to('bash -eo pipefail -c ' + _Q + 'git push' + _Q, "git push"), True)
# A cluster CONTAINING a lowercase `c` is a `-c`, whatever case surrounds it.
# Bare `-C` is noclobber and takes no command.
check("a mixed-case cluster containing c still hands over a command line",
      descends_to('bash -cC ' + _Q + 'git push' + _Q, "git push"), True)
check("bare -C is noclobber, not a command flag",
      shellcmd.shell_c_expansions('bash -C ' + _Q + 'git push' + _Q),
      ['bash -C ' + _Q + 'git push' + _Q])
# The `seen` set: a repeated nested string is not queued twice.
check("an identical nested command is not expanded twice",
      shellcmd.shell_c_expansions(
          'bash -c ' + _Q + 'git push' + _Q + ' ; sh -c ' + _Q + 'git push' + _Q),
      ['bash -c ' + _Q + 'git push' + _Q + ' ; sh -c ' + _Q + 'git push' + _Q,
       "git push"])

# `memories/hooks.md` 5.6: a hot-path guard's correctness suite does not
# exercise its performance envelope, so measure adversarial length separately.
# This runs before every Bash call.
_WIDE = " ; ".join(
    ['bash -c ' + _Q + 'git push ' + str(i) + _Q for i in range(2000)])
_start = time.perf_counter()
_pieces = shellcmd.shell_c_expansions(_WIDE)
_elapsed = time.perf_counter() - _start
check("2000 sibling nested shells all expand", len(_pieces), 2001)
check("and do so in under two seconds", _elapsed < 2.0, True)

# ------------------------------------------------- env -S (--split-string)
#
# `env -S` splits ONE argument into a command line and execs it, so
# `env -S 'bash -c "<cmd>"'` really runs that shell -- verified against real
# env, which printed the stubbed command. But the whole invocation is a single
# already-quoted token and `env` is skipped as a bare wrapper, so the descent
# found no shell and the push ran with the guard silent (ai-config#1973 review,
# round 4 finding 5).
check("env -S hands over its argument as a command line",
      descends_to("env -S 'bash -c \"git push --force origin main\"'",
                  'bash -c "git push --force origin main"'), True)
check("the attached short form is read too",
      descends_to("env -Sbash\\ -c\\ x", "bash -c x") or
      descends_to("env '-Sbash -c x'", "bash -c x"), True)
check("--split-string is the same flag",
      descends_to("env --split-string 'bash -c \"git push --force\"'",
                  'bash -c "git push --force"'), True)
check("the attached long form is read too",
      descends_to("env '--split-string=bash -c \"git push --force\"'",
                  'bash -c "git push --force"'), True)
check("S inside a short cluster counts, as env reads it",
      descends_to("env -vS 'bash -c \"git push --force\"'",
                  'bash -c "git push --force"'), True)
check("a path-spelled env is still env",
      descends_to("/usr/bin/env -S 'bash -c \"git push --force\"'",
                  'bash -c "git push --force"'), True)
check("an ordinary env wrapper is unaffected",
      descends_to("env FOO=1 bash -c 'git push --force'", "git push --force"),
      True)
check("-S on a non-env program hands over nothing",
      shellcmd.nested_shell_commands(["echo", "-S", "bash -c x"]), [])

# The `env` is looked for in a window from the head, not at argv[0] alone.
# Testing only the head asked whether `env` was TYPED first rather than
# whether it RUNS, and every one of these words is already in
# `COMMAND_WRAPPERS`: `command env -S "bash -c '<push>'"` really executes
# (measured) and both guards were silent on it, while the bare `env -S`
# spelling denied (ai-config#3645 pre-merge gate, finding 3).
for _wrapper in ("command", "sudo", "nohup", "exec"):
    check(f"a {_wrapper} before env -S still hands over the command line",
          descends_to(f"{_wrapper} env -S 'bash -c \"git push --force\"'",
                      'bash -c "git push --force"'), True)
check("an env -S past the wrapper window is not searched for",
      shellcmd.nested_shell_commands(
          ["a", "b", "c", "d", "e", "f", "g", "env", "-S", "bash -c x"]), [])

# ------------------------------------------------- source-level hygiene
#
# THIS MODULE QUOTES REGEX SOURCE IN ITS PROSE, so a docstring can carry an
# escape sequence Python reads as invalid --- `(?:export\s+)?` did, in
# `env_value`. The remedy is a raw docstring, and the reason it needs a test
# rather than care is that the failure is INVISIBLE on some interpreters and
# not others: Python 3.11 raises `DeprecationWarning`, which is silent by
# default, while 3.12 and later raise `SyntaxWarning`, which prints on every
# cold-cache import. So a maintainer on 3.11 sees nothing while CI prints the
# warning on every run, and the deprecation ends in a hard `SyntaxError`.
# Asserting on the warning CATEGORY would inherit that split, so this compiles
# the file and reads the message instead.
with warnings.catch_warnings(record=True) as _w:
    warnings.simplefilter("always")
    py_compile.compile(shellcmd.__file__, cfile=os.path.join(
        tempfile.mkdtemp(), "probe.pyc"), doraise=True)
    _escapes = [f"line {x.lineno}: {x.message}" for x in _w
                if "invalid escape" in str(x.message)]
check("the module compiles with no invalid escape sequences", _escapes, [])

# native_path: Git Bash drive paths become paths native git.exe can open.
# Measured on Windows before the helper existed: `git -C /c/Users/x ...` exited
# 128 ("cannot change to '/c/Users/x'"), which made the push guards refuse a
# reviewed cross-repo push or fail open.
for given, want in (
    ("/c/Users/x", "C:/Users/x"),
    ("/C/a b/c", "C:/a b/c"),
    ("/cygdrive/d/work", "D:/work"),
    ("/c", "C:/"),
    ("/c/", "C:/"),
    ("/tmp/x", "/tmp/x"),     # MSYS root, not a drive: unknowable, unchanged
    ("/cc/x", "/cc/x"),       # a two-letter first segment is not a drive
    ("C:/x", "C:/x"),         # already native
    ("rel/x", "rel/x"),
    (None, None),
):
    check(f"native_path({given!r}) on Windows", shellcmd.native_path(given, True), want)
check("native_path leaves /c/... alone off Windows",
      shellcmd.native_path("/c/Users/x", False), "/c/Users/x")

# A `#` inside a word starts no comment; one after a blank does.
for given, want in (
    ("echo x#y; chmod -R u+w /etc", [["echo", "x#y"], ["chmod", "-R", "u+w", "/etc"]]),
    ("sed -i s#a#b#g f && ls", [["sed", "-i", "s#a#b#g", "f"], ["ls"]]),
    ("echo $# ${#A}; ls", [["echo", "$#", "${#A}"], ["ls"]]),
    ("echo x # cd /etc\nls", [["echo", "x"], ["ls"]]),
    ("echo a\\ #b; ls", [["echo", "a #b"], ["ls"]]),
    ("(echo x)#y\nls", [["echo", "x"], ["ls"]]),
):
    check(f"simple_commands({given!r})", shellcmd.simple_commands(given), want)

# The `)` closing a `$(` or `$((` ends no word, so a `#` after it is kept.
for given, want in (
    ("echo $(x)#y; ls", "echo $(x)#y; ls"),
    ("echo $((1))#y; ls", "echo $((1))#y; ls"),
    ("echo $(a $(b))#y; ls", "echo $(a $(b))#y; ls"),
    ("diff <(ls)#x; ls", "diff <(ls)#x; ls"),
    ("tee >(cat)#x; ls", "tee >(cat)#x; ls"),
    ("a=(x y)#z; ls", "a=(x y)#z; ls"),
    ("echo $(x) #y\nls", "echo $(x) \nls"),
    ("(echo x)#y\nls", "(echo x)\nls"),
    ("echo a\\ #b", "echo a\\ #b"),
    ("echo \\ #b; ls", "echo \\ #b; ls"),
):
    check(f"_comment_free({given!r})", shellcmd._comment_free(given), want)

# Push-detector parity (ai-config#1920). no-clobbering-push and
# no-unreviewed-pr each decide whether an argv is a `git push`, and a guard
# that misses one stays silent. One corpus, three readers, one answer.
import importlib.util  # noqa: E402


def _load_hook(name):
    path = os.path.join(os.path.dirname(HERE), "hooks", name + ".py")
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_clobber = _load_hook("no-clobbering-push")
_unreviewed = _load_hook("no-unreviewed-pr")
# Each argv carries git's own answer (checked on git 2.43), so the corpus
# tests correctness as well as agreement.
for argv, is_push in (
    (["git", "push", "origin", "main"], True),
    (["git", "-C", "/repo", "push"], True),
    (["git", "-c", "push.default=current", "push"], True),
    (["git", "--git-dir", "/r/.git", "push"], True),
    (["git", "--git-dir=/r/.git", "push"], True),
    (["git", "--work-tree", "/r", "push"], True),
    (["git", "--namespace", "ns", "push"], True),
    (["git", "--config-env", "user.name=NAME", "push"], True),
    (["git", "--exec-path=/x", "push"], True),
    (["git", "--exec-path", "/x", "push"], False),  # prints the path, exits
    (["git", "--attr-source", "HEAD", "push"], True),
    (["git", "-C", "/repo", "-c", "k=v", "push"], True),
    (["git", "--work-tree=/r", "push"], True),
    (["git", "--config-env=k=v", "push"], True),
    (["git", "-c", "alias.x=push", "push"], True),
    (["git", "-c", "alias.x=push", "status"], False),
    (["git", "push", "--force", "origin", "main"], True),
    (["git", "--no-pager", "push"], True),
    (["git", "-C", "push", "status"], False),
    (["git", "-c", "push"], False),
    (["git", "status"], False),
    (["git", "push-it"], False),
    (["echo", "git", "push"], False),
):
    via_lib = shellcmd.git_subcommand(argv)
    check(f"shellcmd reads {argv} as a push",
          via_lib is not None and via_lib[0] == "push", is_push)
    check(f"no-clobbering-push reads {argv} as a push",
          _clobber._push_argv(argv)[0] is not None, is_push)
    idx = _unreviewed._git_subcommand_index(argv)
    check(f"no-unreviewed-pr reads {argv} as a push",
          idx is not None and argv[idx] == "push", is_push)
    # No case pushes with --dry-run or --delete, so _argv_push agrees too.
    check(f"no-unreviewed-pr's _argv_push reads {argv} as a push",
          _unreviewed._argv_push(argv), is_push)

# ai-config#1915: the words of a redirection are not arguments.
for command, want in (
    ("git push origin main > log 2>&1", ["git", "push", "origin", "main"]),
    ("git push &>> log origin", ["git", "push", "origin"]),
    ("cat < in", ["cat"]),
    ("git commit -F - <<'EOF' --amend\nmsg\nEOF",
     ["git", "commit", "-F", "-", "--amend"]),
    ("bash <<< 'x y' -x", ["bash", "-x"]),
    ("git push origin 2", ["git", "push", "origin", "2"]),
):
    check(f"without_redirections: {command!r}",
          shellcmd.without_redirections(shellcmd.simple_commands(command)[0]),
          want)

# ai-config#1890: text a shell runs from stdin, and text that is only data.
for command, want in (
    ("bash <<EOF\nrun me\nEOF", ["run me\n"]),
    ("cat <<EOF | tee f | sudo bash -s\nrun me\nEOF", ["run me\n"]),
    ("cat <<EOF |\nrun me\nEOF\nsh", []),  # accepted: shell on a later line
    ("bash -o pipefail <<EOF\nrun me\nEOF", ["run me\n"]),
    ("bash /dev/stdin <<EOF\nrun me\nEOF", ["run me\n"]),
    ("cat <<A > n; sh <<-B\ndata\nA\n\trun me\n\tB", ["\trun me\n"]),
    ("sh <<A\nunterminated", ["unterminated"]),
    ("bash <<< 'run me'", ["run me"]),
    ("echo 'run me' | sh", ["run me"]),
    ("printf 'run me\\n' | sh", ["run me\n"]),
    ("echo -n 'run me' | sh", ["run me"]),
    ("echo -e -n 'run me\\n' | sh", ["run me\n"]),
    ("echo -x 'run me' | sh", ["-x run me"]),
    ("printf -- 'run me' | sh", ["run me"]),
    ("printf '%s' 'run me' | sh", ["run me"]),
    ("printf '%s\\n' 'run me' 'and me' | sh", ["run me\nand me\n"]),
    ("printf '%s %s' run | sh", ["run "]),
    ("cat <<EOF\nrun me\nEOF", []),
    ("cat <<EOF > f && bash g\nrun me\nEOF", []),
    ("bash s.sh <<EOF\nrun me\nEOF", []),
    ("bash -c cat <<EOF\nrun me\nEOF", []),
    ("echo 'run me' | grep sh", []),
    ("sh | echo 'run me'", []),
    ("echo 'run me'; sh", []),
):
    check(f"stdin_shell_scripts: {command!r}",
          [script for script, _shell in shellcmd.stdin_shell_scripts(command)],
          want)

# ---------------------- payload_dir, git_target, commands_with_dir (#2026)

for payload, want in (
    ({"cwd": "/p", "tool_input": {"Cwd": "/i"}}, "/i"),
    ({"cwd": "/p", "tool_input": {}}, "/p"),
    ({"cwd": "/p", "tool_input": "not a dict"}, "/p"),
    ({"cwd": "relative"}, os.getcwd()),
    ({}, os.getcwd()),
):
    check(f"payload_dir({payload})", shellcmd.payload_dir(payload), want)


def posix(path):
    """A directory as the cases write it, whichever separator the platform uses."""
    return path.replace(os.sep, "/") if path else path


# `/other`, not a single letter, which is a drive to Git Bash.
for argv, cur, want in (
    (["git", "commit", "-m", "x"], "/a", (["git", "commit", "-m", "x"], "/a")),
    (["git", "-C", "b", "commit"], "/a", (["git", "commit"], "/a/b")),
    (["git", "-C", "b", "-C", "c", "commit"], "/a",
     (["git", "commit"], "/a/b/c")),
    (["git", "-C", "/other", "commit"], None, (["git", "commit"], "/other")),
    (["git", "-C", "b", "commit"], None, (["git", "commit"], None)),
    (["git", "-C", "$d", "commit"], "/a", (["git", "commit"], None)),
    (["git", "-c", "k=v", "commit"], "/a", (["git", "commit"], "/a")),
    (["git", "--git-dir=/b/.git", "commit"], "/a", (["git", "commit"], None)),
    (["git", "--work-tree", "/b", "commit"], "/a", (["git", "commit"], None)),
    (["git"], "/a", (["git"], "/a")),
):
    rest, where = shellcmd.git_target(argv, cur)
    check(f"git_target({argv}, {cur})", (rest, posix(where)), want)

for command, want in (
    ("cd b && ls", ["/a", "/a/b"]),
    ("(cd b); ls", ["/a", "/a"]),
    ('cd "$d"; ls', ["/a", None]),
    ("cd b | cat; ls", ["/a", None, None]),
):
    check(f"commands_with_dir({command!r})",
          [posix(d) for _argv, d in shellcmd.commands_with_dir(command, "/a")], want)
check("commands_with_dir: an unparseable command is None",
      shellcmd.commands_with_dir("echo 'open", "/a"), None)

if failures:
    print("FAILED:")
    for line in failures:
        print("  " + line)
    sys.exit(1)
print("all tests passed")
