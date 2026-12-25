"""只读工具：路径边界、行号输出、grep、受限 bash"""
from hy_agent.repo import Workspace
from hy_agent.tools.builtin.bash import BashTool
from hy_agent.tools.builtin.git_tools import GitDiffTool, GitLogTool
from hy_agent.tools.builtin.readonly import (
    GrepTool,
    ListDirTool,
    PyIndexTool,
    ReadFileTool,
    RunTestsTool,
)


def make_workspace(git_repo):
    git_repo.write("src/app.py", "def add(a, b):\n    return a + b\n")
    git_repo.write("README.md", "# demo\n\n加法的实现见 app.py\n")
    git_repo.write(".venv/hidden.py", "x = 1\n")
    git_repo.commit("init")
    return Workspace(git_repo.root)


async def test_read_file_has_line_numbers(git_repo):
    tool = ReadFileTool(make_workspace(git_repo))
    out = await tool.execute(path="src/app.py")
    assert "1| def add(a, b):" in out
    assert "2| " in out
    assert "src/app.py" in out


async def test_read_file_range_and_errors(git_repo):
    tool = ReadFileTool(make_workspace(git_repo))
    out = await tool.execute(path="src/app.py", start=2, end=2)
    assert "2|     return a + b" in out
    assert "def add" not in out

    for bad in ({"path": "src/app.py", "start": 5, "end": 2}, {"path": "src/nope.py"}):
        try:
            await tool.execute(**bad)
        except ValueError:
            pass
        else:  # pragma: no cover
            raise AssertionError(f"{bad} 应当报错")


async def test_read_file_rejects_escape(git_repo):
    tool = ReadFileTool(make_workspace(git_repo))
    try:
        await tool.execute(path="../../etc/passwd")
    except Exception as e:
        assert "超出工作区" in str(e)
    else:  # pragma: no cover
        raise AssertionError("越界路径必须被拒绝")


async def test_list_dir_skips_noise_dirs(git_repo):
    tool = ListDirTool(make_workspace(git_repo))
    out = await tool.execute(path=".", depth=2)
    assert "src/" in out
    assert "app.py" in out
    assert ".venv" not in out


async def test_grep_returns_path_line_and_reports_miss(git_repo):
    tool = GrepTool(make_workspace(git_repo))
    out = await tool.execute(pattern=r"def add", glob="*.py")
    assert "src/app.py:1:" in out

    miss = await tool.execute(pattern="不存在的字符串")
    assert "未匹配到" in miss


async def test_grep_rejects_bad_regex(git_repo):
    tool = GrepTool(make_workspace(git_repo))
    try:
        await tool.execute(pattern="([")
    except ValueError as e:
        assert "正则" in str(e)
    else:  # pragma: no cover
        raise AssertionError("非法正则应当报错")


async def test_bash_tool_refuses_write_commands(git_repo):
    tool = BashTool(make_workspace(git_repo))
    out = await tool.execute(cmd="rm -rf src")
    assert "拒绝" in out


async def test_bash_tool_runs_read_only_command(git_repo):
    tool = BashTool(make_workspace(git_repo))
    out = await tool.execute(cmd="git log --oneline -1")
    assert "exit=0" in out
    assert "init" in out


async def test_git_tools_work(git_repo):
    workspace = make_workspace(git_repo)
    git_repo.write("src/app.py", "def add(a, b):\n    return b + a\n")
    git_repo.commit("swap")

    diff = await GitDiffTool(workspace).execute(base="HEAD~1..HEAD", path="src/app.py")
    assert "return b + a" in diff

    log = await GitLogTool(workspace).execute(limit=2)
    assert "swap" in log and "init" in log


async def test_run_tests_really_executes_and_collects(git_repo):
    """run_tests 是「该跑哪些测试」的验证工具，必须真跑一次，而不是只有单测断言它的参数"""
    repo = git_repo
    repo.write("tests/test_ok.py", "def test_ok():\n    assert 1 + 1 == 2\n")
    repo.commit("add test")
    tool = RunTestsTool(Workspace(repo.root))

    run = await tool.execute(targets=["tests/test_ok.py"])
    assert "exit=0" in run
    assert "1 passed" in run

    collect = await tool.execute(targets=["tests/test_ok.py"], collect_only=True)
    assert "test_ok" in collect
    assert "passed" not in collect


async def test_py_index_tool_queries(git_repo):
    workspace = make_workspace(git_repo)
    tool = PyIndexTool(workspace)

    stats = await tool.execute(query="stats")
    assert "'files'" in stats

    symbols = await tool.execute(query="symbols", target="add")
    assert "src/app.py:1 function add" in symbols

    dependents = await tool.execute(query="dependents", target="src/app.py")
    assert "没有" in dependents  # 没有别的模块 import 它

    try:
        await tool.execute(query="unknown", target="x")
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("未知 query 应当报错")
