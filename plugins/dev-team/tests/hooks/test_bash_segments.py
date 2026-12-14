"""Unit tests for hooks/lib/bash_segments.py."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

sys.path.insert(0, str(_REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"))

import bash_segments as bs


def _argvs(command):
    return [s.argv for s in bs.parse(command)]


def test_simple_command_is_one_segment():
    assert _argvs("git status -sb") == [["git", "status", "-sb"]]


@pytest.mark.parametrize("op", ["&&", "||", ";", "|", "&", "|&", "\n"])
def test_operators_split_segments(op):
    assert _argvs(f"ls {op} pwd") == [["ls"], ["pwd"]]


def test_operator_inside_quotes_does_not_split():
    assert _argvs("echo 'a && b' \"c; d\"") == [["echo", "a && b", "c; d"]]


def test_backslash_escapes_an_operator():
    assert _argvs(r"echo a\;b") == [["echo", "a;b"]]


def test_command_substitution_becomes_its_own_segment():
    assert _argvs("echo $(rm -rf x)") == [["rm", "-rf", "x"], ["echo", "$(...)"]]


def test_backticks_become_their_own_segment():
    assert ["curl", "evil"] in _argvs("echo `curl evil`")


def test_substitution_inside_double_quotes_is_lifted():
    assert ["rm", "x"] in _argvs('echo "a $(rm x) b"')


def test_subshell_body_is_lifted_as_its_own_segments():
    assert _argvs("git status && (cd d && rm x)") == [
        ["git", "status"],
        ["cd", "d"],
        ["rm", "x"],
    ]


def test_heredoc_body_is_data_not_commands():
    cmd = "git commit -m \"$(cat <<'EOF'\nfix: a; rm -rf /\nEOF\n)\""
    flat = [a for argv in _argvs(cmd) for a in argv]
    assert "rm" not in flat
    assert ["git", "commit", "-m", "$(...)"] in _argvs(cmd)


def test_top_level_heredoc_body_is_skipped():
    assert _argvs("cat <<EOF\nrm -rf /\nEOF\nls") == [["cat"], ["ls"]]


@pytest.mark.parametrize(
    "wrapped",
    [
        "time ls",
        "env FOO=1 ls",
        "nice -n 5 ls",
        "nohup ls",
        "command ls",
        "FOO=bar ls",
        "timeout 5 ls",
        "env -i A=b ls",
    ],
)
def test_wrappers_are_stripped(wrapped):
    assert _argvs(wrapped) == [["ls"]]


@pytest.mark.parametrize(
    ("command", "redirects"),
    [
        ("flock f git push", ["> f"]),
        ("flock -n -w 5 lock git push", ["> lock"]),
        ("flock -- f git push", ["> f"]),
        ("flock - git push", ["> -"]),
        ("taskset 0x1 git push", []),
        ("taskset -c 0-2 git push", []),
        ("caffeinate -i -t 9 git push", []),
        ("chrt -f 10 git push", []),
        ("unbuffer -p git push", []),
        ("ltrace -f git push", []),
        ("ltrace -x main -w 5 git push", []),
        ("chrt --other git push", []),
        ("chrt -o -- git push", []),
        ("chrt -o +0 git push", []),
        ("chrt -o ' 0' git push", []),
    ],
)
def test_process_wrappers_are_stripped(command, redirects):
    segment = bs.parse(command)[0]
    assert segment.argv == ["git", "push"], command
    assert segment.redirects == redirects and not segment.opaque_reason


@pytest.mark.parametrize(
    ("command", "redirects"),
    [
        ("chroot root git push", []),
        ("firejail git push", []),
        ("strace -f -o out git push", ["> out"]),
        ("strace -oout git push", ["> out"]),
        ("strace --output=out git push", ["> out"]),
        ("strace --output out git push", ["> out"]),
        ("ltrace -o out git push", ["> out"]),
    ],
)
def test_wrappers_that_change_what_runs_are_untrusted(command, redirects):
    segment = bs.parse(command)[0]
    assert segment.argv == ["git", "push"], command
    assert segment.redirects == redirects and segment.untrusted_reason


@pytest.mark.parametrize(
    "command",
    [
        "flock -c 'git push' f",
        "taskset -p 1 123",
        "chrt -p 10 123",
        "strace -p 123",
        "watch git push",
        "firejail --net=none git push",
        "flock -xn f git push",
        "flock f -c 'git push'",
        "flock -n 9 --command 'git push'",
        "flock -- f -c 'git push'",
        "nohup - git push",
    ],
)
def test_wrapper_forms_with_no_plain_command_word_are_opaque(command):
    assert bs.parse(command)[0].opaque_reason, command


def test_xargs_wrapper_is_stripped_with_its_flags():
    assert _argvs("ls | xargs -I {} -n 1 rm {}") == [["ls"], ["rm", "{}"]]


def test_bash_dash_c_recurses_into_the_script():
    assert _argvs("bash -c 'ls && rm -rf x'") == [["ls"], ["rm", "-rf", "x"]]


def test_nested_shell_wrappers_recurse():
    assert ["rm", "x"] in _argvs("sh -c \"bash -c 'rm x'\"")


def test_variable_as_command_is_opaque():
    [seg] = bs.parse("$CMD arg")
    assert seg.opaque_reason


def test_plain_command_is_not_opaque():
    assert bs.parse("ls")[0].opaque_reason == ""


def test_output_redirect_is_recorded_apart_from_argv():
    [seg] = bs.parse("echo hi > out.txt")
    assert seg.argv == ["echo", "hi"] and seg.redirects == ["> out.txt"]


def test_fd_duplication_is_not_a_file_redirect():
    [seg] = bs.parse("make 2>&1")
    assert seg.argv == ["make"] and seg.redirects == []


def test_redirect_to_dev_null_is_recorded():
    [seg] = bs.parse("ls > /dev/null 2>&1")
    assert seg.redirects == ["> /dev/null"]


@pytest.mark.parametrize(
    "broken",
    ["echo 'open", 'echo "open', "echo $(open", "echo `open", "ls (", "echo a\\"],
)
def test_unparseable_commands_raise(broken):
    with pytest.raises(bs.Unparseable):
        bs.parse(broken)


@pytest.mark.parametrize(
    "command",
    [
        "env -S 'curl x'",
        "env --split-string='curl x'",
        "env",
        "time",
        "FOO=1 ls",
        "xargs find . -delete",
        "exec -a x ls",
        "ls ${X:--delete}",
        "echo {a,b}",
        "env --unset=A ls",
        "time -o out ls",
    ],
)
def test_unknowable_command_or_arguments_are_flagged(command):
    segments = bs.parse(command)
    assert any(s.opaque_reason or s.untrusted_reason for s in segments), command


@pytest.mark.parametrize("command", ["ls -la", "git status"])
def test_plain_commands_are_not_flagged(command):
    seg = bs.parse(command)[-1]
    assert not seg.opaque_reason and not seg.untrusted_reason


def test_reserved_words_are_stripped():
    assert [s.argv for s in bs.parse("if true; then rm -rf x; fi")] == [
        ["true"],
        ["rm", "-rf", "x"],
        ["fi"],
    ]
    assert [s.argv[0] for s in bs.parse("! rm x")] == ["rm"]


def test_bash_c_keeps_wrapper_redirects():
    assert any(">" in r for r in bs.parse("bash -c 'ls' > out")[0].redirects)


def test_quoted_redirect_target_and_clobber():
    assert bs.parse("ls > 'a b'")[0].redirects == ["> a b"]
    assert bs.parse("ls >| out")[0].redirects == [">| out"]


def test_escaped_heredoc_delimiter_is_unquoted():
    assert [s.argv[0] for s in bs.parse("cat <<\\EOF\nrm -rf x\nEOF\nls")] == [
        "cat",
        "ls",
    ]


def test_substitution_output_in_arguments_is_untrusted():
    assert bs.parse("echo $(date)")[-1].untrusted_reason


def test_unquoted_heredoc_body_substitution_is_lifted():
    argvs = [s.argv for s in bs.parse("cat <<EOF\n$(touch x)\nEOF")]
    assert ["touch", "x"] in argvs


def test_quoted_heredoc_body_is_data():
    assert [s.argv for s in bs.parse("cat <<'EOF'\n$(touch x)\nEOF")] == [["cat"]]


def test_dangerous_bare_assignment_is_kept_untrusted_and_harmless_one_dropped():
    assert bs.parse("PATH=/x")[0].untrusted_reason
    assert bs.parse("FOO=1") == []


def test_no_private_sentinel_leaks_into_output():
    for command in ("env -S 'echo $HOME'", "(ls) > 'a{b'", "echo '$x' \"{a}\""):
        for seg in bs.parse(command):
            assert not any("" in w or "" in w for w in [*seg.argv, *seg.redirects])


@pytest.mark.parametrize(
    "command",
    [
        "FOO=1 bash -c 'ls'",
        "env A=1 bash -c ls",
        "./bash -c ls",
        "time ./sh -c pwd",
        "env -S'curl x'",
    ],
)
def test_wrapper_trust_reaches_the_inner_segment(command):
    segments = bs.parse(command)
    assert segments and all(s.untrusted_reason or s.opaque_reason for s in segments)


def test_shell_c_option_forms():
    assert [s.argv for s in bs.parse("bash -lc 'rm -rf x'")] == [["rm", "-rf", "x"]]
    assert [s.argv for s in bs.parse("bash -o errexit -c 'rm x'")] == [["rm", "x"]]


def test_deep_nesting_is_rejected_and_eight_levels_parse():
    with pytest.raises(bs.Unparseable, match="nests too deeply"):
        bs.parse("$(" * 12 + "ls" + ")" * 12)
    segments = bs.parse("echo " + "$(echo " * 8 + "ls" + ")" * 8)
    assert len(segments) == 9 and segments[0].argv == ["echo", "ls"]
    with pytest.raises(bs.Unparseable, match="nests too deeply"):
        bs.parse("echo " + "$(echo " * 9 + "ls" + ")" * 9)


def test_bash_script_after_an_operand_is_not_a_c_script():
    assert bs.parse("bash script.sh -c x")[0].argv == ["bash", "script.sh", "-c", "x"]


def test_escaped_backtick_in_unquoted_heredoc_is_text():
    assert [s.argv for s in bs.parse("cat <<EOF\nRun \\`make\\` now\nEOF")] == [["cat"]]


@pytest.mark.parametrize(
    "command", ["echo $((1+2))", "echo $(((1+2)*3))", "echo $(( (1) + (2) ))"]
)
def test_arithmetic_expansion_stays_one_segment(command):
    assert [s.argv[0] for s in bs.parse(command)] == ["echo"]


def test_deeply_nested_arithmetic_parses_without_rescanning_blowup():
    command = "echo $(" + "$((" * 40 + "1" + "))" * 40 + ")"
    assert bs.parse(command)


@pytest.mark.parametrize(
    "command",
    [
        "echo $'\\'' ; git push #'",
        "echo $(echo $'\\'' ) ; git push",
        "cat > $'a\\'b' ; git push",
    ],
)
def test_ansi_c_string_cannot_hide_a_following_command(command):
    assert ["git", "push"] in _argvs(command)


def test_ansi_c_string_is_treated_as_an_expansion():
    assert bs.parse("echo $'x'")[0].untrusted_reason
    assert bs.parse("$'rm' x")[0].opaque_reason


@pytest.mark.parametrize(
    "command",
    [
        "bash -O extglob -c 'git push'",
        "bash +O extglob -c 'git push'",
        "bash +x -c 'git push'",
        "bash -c -e 'git push'",
        "bash -co errexit 'git push'",
        "bash -Oc extglob 'git push'",
        "bash --noprofile -c 'git push'",
        "bash -c - 'git push'",
        "bash -c -- 'git push'",
    ],
)
def test_shell_option_forms_cannot_hide_the_c_script(command):
    assert _argvs(command) == [["git", "push"]]


@pytest.mark.parametrize(
    "command",
    [
        "bash",
        "sh script.sh",
        "bash -s",
        "zsh -c",
        ". ./x.sh",
        "source x.sh",
        "bash +c 'git push'",
        "sh -x -- -c 'git push'",
    ],
)
def test_shell_reading_a_file_or_stdin_is_opaque(command):
    segments = bs.parse(command)
    assert len(segments) == 1 and segments[0].opaque_reason


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("eval 'git push && ls'", [["git", "push"], ["ls"]]),
        ("eval echo ';' git push", [["echo"], ["git", "push"]]),
        ("eval -- 'git push'", [["git", "push"]]),
    ],
)
def test_eval_is_judged_by_its_script(command, expected):
    assert _argvs(command) == expected


def test_eval_keeps_its_wrapper_trust_and_redirects():
    assert bs.parse("FOO=1 eval ls")[0].untrusted_reason
    assert bs.parse("eval 'ls' > out")[0].redirects == ["> out"]


@pytest.mark.parametrize("command", ["eval '' > out", "bash -c '' > out", "eval > out"])
def test_empty_wrapped_script_keeps_the_wrapper_redirect(command):
    assert [(s.argv, s.redirects) for s in bs.parse(command)] == [([], ["> out"])]


def test_coproc_is_judged_by_the_command_it_runs():
    assert _argvs("coproc git push") == [["git", "push"]]
    assert _argvs("coproc NAME { git push; }")[0] == ["git", "push"]
    assert _argvs("coproc { git push; }")[0] == ["git", "push"]


@pytest.mark.parametrize(
    "command",
    ["time -o out ls", "time --output=out ls", "time --output out ls", "time -oout ls"],
)
def test_time_output_file_is_recorded_as_a_redirect(command):
    assert bs.parse(command)[0].redirects == ["> out"]


@pytest.mark.parametrize(
    "command",
    [
        "echo $$'\\' ; git push ; #'",
        "echo $(echo $$'\\' ) ; git push #')",
        "bash -c + 'git push'",
        "eval -- 'git push'",
    ],
)
def test_pid_option_and_end_of_options_forms_cannot_hide_a_command(command):
    assert ["git", "push"] in _argvs(command)


def test_ansi_c_string_after_a_pid_expansion_is_still_read():
    assert _argvs("echo $$$'a\\'b' ; git push") == [
        ["echo", "$$$a\\'b"],
        ["git", "push"],
    ]


def test_quoted_glob_in_a_shell_script_stays_parseable():
    assert _argvs("bash -c 'ls *.py'") == [["ls", "*.py"]]
    assert _argvs("eval 'ls *.py'") == [["ls", "*.py"]]
    assert _argvs('bash -c "find . -name \\*.py"') == [["find", ".", "-name", "*.py"]]


@pytest.mark.parametrize("command", ["[ -f x ]", "[[ -f x ]]"])
def test_test_brackets_are_a_command_not_a_glob(command):
    assert not bs.parse(command)[0].opaque_reason


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("nice -- git status", ["git", "status"]),
        ("timeout -- 30 npm test", ["npm", "test"]),
        ("sudo -- git push", ["git", "push"]),
    ],
)
def test_wrapper_end_of_options_marker_is_not_an_unknown_option(command, expected):
    segment = bs.parse(command)[0]
    assert segment.argv == expected and not segment.opaque_reason


@pytest.mark.parametrize(
    "command",
    [
        "x=${y:- #}; rm -rf q",
        "x=${y:-<<X }; rm -rf q",
        "echo ${y:- #}; rm -rf q",
        "ls > ${y:- #}; rm -rf q",
    ],
)
def test_parameter_expansion_is_one_word(command):
    assert ["rm", "-rf", "q"] in _argvs(command)


def test_substitution_inside_parameter_expansion_is_lifted():
    assert ["rm", "q"] in _argvs("echo ${y:-$(rm q)}")


@pytest.mark.parametrize(
    "command",
    [
        "x='a[$(rm -rf q)]'; y=$((x))",
        "x='a[$(rm -rf q)]'; echo $((x))",
        "echo $[x]",
        "echo ${a[x]}",
        "let x",
        "[[ x -eq 1 ]]",
        "test -v 'a[$(id)]'",
        "printf -vPATH x",
        'y="${a[x]}"',
        'y="$[x]"',
        "cat < ${a[x]}",
        "cat <<< $[x]",
        "cat <<E\n$((x))\nE",
        "y=${s:x}",
        "y=${s:0:x}",
        "[[ -v a[x] ]]",
        "unset a[x]",
        "read a[x] <<<1",
        "declare a[x]=1",
        "declare -i n=x",
        "echo $(($1))",
        "echo $[$1]",
        "echo ${@:x}",
        "echo ${a[@]:x}",
        "echo $((\nx))",
        "echo $(( (1)+x ))",
        "echo ${!r}",
        "read 'a[$(/???/??)]' <<<1",
        'unset "$x"',
        "declare -n r=a",
        "[[ -n a && x -eq 1 ]]",
        "[[ ( x -eq 1 ) ]]",
        "[[ -n a && -v a[x] ]]",
        "y=$(( ((1))+x ))",
        'cat <<< "$(( ((1))+x ))"',
        "y=${$:x}",
        "y=${?:x}",
        "[[ 1 && -v x && 1 ]]",
        "[[ 1 && test -eq 1 ]]",
        "if [[ 1 && -v x && 1 ]]; then :; fi",
        "! [[ 1 && test -eq 1 && 1 ]]",
        "[[ ( -v x ) ]]",
        "[[ ']]' && test -eq 1 ]]",
        "[[ ( test -eq 1 ) ]]",
        "echo ${x@P}",
        "cat < ${x@P}",
        "cat <<EOF\n${x@P}\nEOF",
        "echo ${(e)x}",
        "RANDOM='a[x]'; ls",
        "RANDOM+=x",
        "RANDOM[0]='a[x]'; true",
        "SRANDOM=x",
        "HISTCMD='a[x]'; true",
        "OPTIND=x",
        "y=${(P)x}",
    ],
)
def test_arithmetic_on_a_variable_is_flagged_as_evaluated(command):
    assert any(s.evaluated_reason for s in bs.parse(command)), command


@pytest.mark.parametrize(
    "command",
    [
        "echo $((1+2))",
        "echo $(( (1) + (2) ))",
        "echo $(( ((1))+2 ))",
        'echo "$((2*3))" "$((1?2:3))"',
        "RANDOM=5",
        "OPTIND=1",
        "echo ${a[0]}",
        "echo ${#a[@]}",
        "[[ -f x ]]",
        "echo ${y:-x}",
        "echo ${s:1:2}",
        "echo '${a[x]}'",
        "[ $x -eq 1 ]",
        "grep -v x f",
        "read -r line",
    ],
)
def test_arithmetic_on_constants_is_not_flagged(command):
    segments = bs.parse(command)
    assert not any(s.opaque_reason or s.evaluated_reason for s in segments), command


@pytest.mark.parametrize(
    "command", ["printf 'a[b]\\n'", "[ a[b] = x ]", "test a[b] = x"]
)
def test_bracket_text_outside_a_variable_name_is_not_flagged(command):
    assert not any(s.evaluated_reason for s in bs.parse(command)), command


def test_evaluated_segment_keeps_its_command_word():
    [segment] = bs.parse("git push $((x))")
    assert segment.argv[:2] == ["git", "push"] and not segment.opaque_reason


@pytest.mark.parametrize(
    "command", ["{r..r}m -rf q", "r{m..m} -rf q", "{1..9..2}; rm -rf q"]
)
def test_letter_and_stepped_brace_ranges_are_expansions(command):
    assert bs.parse(command)[0].opaque_reason


def test_double_quoted_parameter_expansion_nests_its_quotes():
    assert ["git", "push"] in _argvs('x="${y:-"\'"}"; git push #\'')


@pytest.mark.parametrize(
    "command", ["x=\"${y:-'}\"; git push #'", 'x="${y:-$\'}"; git push #\'}"']
)
def test_single_quote_in_a_double_quoted_parameter_is_unparseable(command):
    """bash reads the `'` as a quote; zsh and POSIX sh read it as text."""
    with pytest.raises(bs.Unparseable):
        bs.parse(command)


@pytest.mark.parametrize(
    "command",
    ['echo "$\\\n(git push)"', "cat < ${x:-$\\\n(id)}", "echo $(( $\\\n(id) ))"],
)
def test_line_continuation_in_quotes_or_a_parameter_is_unparseable(command):
    """bash joins the lines before it reads `$(`, so the substitution runs."""
    with pytest.raises(bs.Unparseable):
        bs.parse(command)


def test_bare_brace_in_a_parameter_is_unparseable():
    """zsh pairs the `{` with the next `}`, so `git push` runs there; bash
    ends the expansion at the first `}` and reads the rest as a comment."""
    with pytest.raises(bs.Unparseable):
        bs.parse("echo ${y:-{} #}; git push")


def test_quote_nested_in_a_parameter_inside_a_substitution_does_not_close_it():
    assert ["git", "push"] in _argvs('echo "$(echo "${y:-"a)"}"; git push)"')


def test_chrt_priority_is_an_ascii_number():
    """strtol reads no other digits, so chrt 2.41+ runs `٣` as the command."""
    assert bs.parse("chrt -o ٣ git push")[0].argv[0] == "٣"


@pytest.mark.parametrize(
    "command",
    [
        "strace -p 123 git push",
        "ltrace -p 1 git push",
        "taskset -p 1 git push",
        "chrt -p 10 git push",
        "chrt -m git push",
    ],
)
def test_a_pid_or_query_option_hides_no_command(command):
    """After `-p PID` the rest names no command bash would run."""
    assert "runs no plain command word" in bs.parse(command)[0].opaque_reason


def test_chrt_without_a_command_after_end_of_options_is_opaque():
    assert bs.parse("chrt -f --")[0].opaque_reason


def test_chrt_priority_does_not_take_trailing_whitespace():
    assert bs.parse("chrt -o '0 ' git push")[0].argv[0] == "0 "


@pytest.mark.parametrize(
    "command",
    [
        "strace -o '|git push' true",
        "strace -o'!git push' true",
        "strace --output='|git push' true",
        "strace -o{x,'|git push'} true",
        'strace -o "$P" true',
        "strace -o ?git true",
        "ltrace -o [a]git true",
    ],
)
def test_an_output_file_that_can_name_a_command_is_opaque(command):
    """strace/ltrace pipe output to `|cmd` or `!cmd`; an expansion or glob
    can build that name."""
    assert "can pipe its output" in bs.parse(command)[0].opaque_reason
