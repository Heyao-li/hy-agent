"""仓库层：git 变更解析与 Python 静态索引"""
from hy_agent.repo import PyIndex, Workspace, changed_files, changed_symbols
from hy_agent.repo import git
from hy_agent.repo.workspace import PathEscapeError
from hy_agent.repo.pyindex import parse_symbols

CORE = '''"""核心模块"""


def add(a, b):
    return a + b


class Greeter:
    def greet(self, name):
        return f"hi {name}"
'''

USE = """from pkg.core import add


def twice(x):
    return add(x, x)
"""

TEST = """from pkg.core import add


def test_add():
    assert add(1, 2) == 3
"""


def seed(repo):
    repo.write("pkg/__init__.py", "")
    repo.write("pkg/core.py", CORE)
    repo.write("pkg/use.py", USE)
    repo.write("tests/test_core.py", TEST)
    return repo.commit("init")


def test_changed_files_and_symbols(git_repo):
    seed(git_repo)
    git_repo.write("pkg/core.py", CORE.replace("return a + b", "return b + a"))
    git_repo.commit("swap")

    changed = changed_files("HEAD~1..HEAD", cwd=git_repo.root)
    assert [f.path for f in changed] == ["pkg/core.py"]

    index = PyIndex(git_repo.root)
    symbols = changed_symbols("HEAD~1..HEAD", index, cwd=git_repo.root)
    # 改的是 add 的函数体，不应把整个文件都算上
    assert symbols == {"pkg/core.py": ["add"]}


def test_changed_ranges(git_repo):
    seed(git_repo)
    git_repo.write("pkg/core.py", CORE.replace("return a + b", "return b + a"))
    git_repo.commit("swap")

    ranges = git.changed_line_ranges("HEAD~1..HEAD", "pkg/core.py", cwd=git_repo.root)
    assert ranges == [(5, 5)]


def test_index_finds_dependents_and_tests(git_repo):
    seed(git_repo)
    index = PyIndex(git_repo.root)

    dependents = index.dependents("pkg/core.py")
    assert "pkg/use.py" in dependents
    assert "tests/test_core.py" in dependents

    assert index.tests_for(["pkg/core.py"]) == ["tests/test_core.py"]


def test_index_symbols_and_lookup(git_repo):
    seed(git_repo)
    index = PyIndex(git_repo.root)

    names = [s.qualname for s in index.symbols_of("pkg/core.py")]
    assert "add" in names
    assert "Greeter.greet" in names

    # 行 10 落在 Greeter.greet 里（取最内层符号）
    symbol = index.symbol_at("pkg/core.py", 10)
    assert symbol is not None and symbol.qualname == "Greeter.greet"

    hit = index.search("greeter.")
    assert [s.qualname for s in hit] == ["Greeter.greet"]


def test_module_name_strips_src_prefix(git_repo):
    repo = git_repo
    repo.write("src/app/main.py", "def run():\n    return 1\n")
    repo.commit("src layout")
    index = PyIndex(repo.root)
    assert index.modules["src/app/main.py"].module == "app.main"


def test_relative_import_resolution(git_repo):
    repo = git_repo
    repo.write("pkg/__init__.py", "")
    repo.write("pkg/a.py", "def f():\n    return 1\n")
    repo.write("pkg/b.py", "from .a import f\n\n\ndef g():\n    return f()\n")
    repo.commit("relative")
    index = PyIndex(repo.root)
    assert "pkg/b.py" in index.dependents("pkg/a.py")


def test_parse_symbols_on_source():
    symbols = parse_symbols("def outer():\n    def inner():\n        pass\n", "x.py")
    assert [s.qualname for s in symbols] == ["outer", "outer.inner"]
    # 函数里的嵌套函数仍然是函数，不是方法
    assert symbols[1].kind == "function"


def test_syntax_error_file_does_not_break_index(git_repo):
    repo = git_repo
    repo.write("ok.py", "def f():\n    return 1\n")
    repo.write("broken.py", "def f(:\n")
    repo.commit("broken")
    index = PyIndex(repo.root)
    assert index.modules["broken.py"].error
    assert index.stats()["errors"] == 1


def test_workspace_blocks_escape(git_repo):
    workspace = Workspace(git_repo.root)
    assert workspace.resolve("pkg/core.py").name == "core.py"
    assert workspace.relative(git_repo.root / "pkg" / "core.py") == "pkg/core.py"

    try:
        workspace.resolve("../../etc/passwd")
    except PathEscapeError:
        pass
    else:  # pragma: no cover
        raise AssertionError("越界路径应当报错")


def test_files_at_filters_history_snapshot(git_repo):
    first = seed(git_repo)
    git_repo.write("pkg/later.py", "x = 1\n")
    git_repo.commit("later")

    assert "pkg/later.py" not in git.files_at(first, cwd=git_repo.root)
    assert "pkg/later.py" in git.files_at("HEAD", cwd=git_repo.root)
