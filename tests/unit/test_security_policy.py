"""只读策略：工具白名单、bash 命令白名单、参数级检查"""
from hy_agent.security.policy import AllowAll, ReadOnlyPolicy


def policy(root="."):
    return ReadOnlyPolicy(root=root)


def test_read_tools_allowed():
    p = policy()
    for tool in ("read_file", "list_dir", "grep", "git_diff", "py_index", "run_tests"):
        assert p.check(tool, {}).allow is True, tool


def test_write_and_unknown_tools_denied():
    p = policy()
    assert p.check("write_file", {}).allow is False
    assert p.check("edit_file", {}).allow is False
    assert p.check("deploy_everything", {}).allow is False
    assert "只读" in p.check("write_file", {}).reason


def test_allow_all_is_opt_in_only():
    assert AllowAll().check("write_file", {}).allow is True


def test_bash_allows_read_only_commands():
    p = policy()
    for cmd in ("git log --oneline -5", "ls src", "grep -rn foo src", "wc -l README.md"):
        assert p.check_bash(cmd).allow is True, cmd


def test_bash_rejects_shell_metachars():
    p = policy()
    for cmd in ("ls > out.txt", "cat a.txt | grep x", "ls; rm -rf x", "echo $(whoami)", "cat `id`"):
        decision = p.check_bash(cmd)
        assert decision.allow is False, cmd


def test_bash_rejects_write_commands():
    p = policy()
    for cmd in ("rm -rf src", "mv a b", "touch x.py", "npm install", "curl http://x"):
        assert p.check_bash(cmd).allow is False, cmd


def test_bash_rejects_git_write_subcommands():
    p = policy()
    assert p.check_bash("git status").allow is True
    for cmd in ("git push origin master", "git commit -m x", "git checkout -- .", "git config user.name x"):
        assert p.check_bash(cmd).allow is False, cmd


def test_bash_rejects_paths_outside_root(tmp_path):
    p = ReadOnlyPolicy(root=tmp_path)
    assert p.check_bash("ls src").allow is True
    assert p.check_bash("ls /etc/passwd").allow is False
    assert p.check_bash(f"ls {tmp_path}/src").allow is True


def test_find_delete_rejected():
    assert policy().check_bash("find . -name '*.pyc' -delete").allow is False


def test_run_tests_targets_must_stay_inside():
    p = policy()
    assert p.check("run_tests", {"targets": ["tests/unit/test_budget.py"]}).allow is True
    assert p.check("run_tests", {"targets": ["../../etc"]}).allow is False
    assert p.check("run_tests", {"targets": ["tests; rm -rf x"]}).allow is False
