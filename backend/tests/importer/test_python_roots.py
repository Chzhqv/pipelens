"""Calls between files when a Python package sits in a sub-folder of the project (`backend/pkg`, `src/pkg`, ...).

The import roots are read from the files; nothing is installed or run. Ids keep the full folder path.
"""

import pytest

from pipelens.importer.languages.python.declared import import_names, read_declared
from pipelens.importer.pipeline import collect_all
from tests.importer.helpers import write_project

PACKAGE = {
    "pkg/__init__.py": "from .util import helper\n",
    "pkg/util.py": "def helper():\n    return 1\n\n\nclass Box:\n    def __init__(self):\n        pass\n\n    def open(self):\n        pass\n",
    "pkg/main.py": (
        "import pkg.util\n"
        "import pkg.util as u\n"
        "from pkg import util\n"
        "from pkg.util import Box, helper\n"
        "from pkg import helper as again\n"
        "from .util import helper as near\n"
        "def plain():\n    helper()\n"
        "def dotted():\n    pkg.util.helper()\n"
        "def alias():\n    u.helper()\n"
        "def module():\n    util.helper()\n"
        "def relative():\n    near()\n"
        "def reexport():\n    again()\n"
        "def made():\n    box = Box()\n    box.open()\n"
        "def given(box: Box):\n    box.open()\n"
        "class Big(Box):\n    def use(self):\n        self.open()\n"
        "class Holder:\n    def __init__(self, box: Box):\n        self.box = box\n\n    def use(self):\n        self.box.open()\n"
    ),
}


def project_facts(root):
    return collect_all(str(root), root / "_unused", "imp_test")[2]


def links(root) -> set[tuple[str, str]]:
    return {(e.caller.removeprefix("fn:"), e.callee.removeprefix("fn:")) for e in project_facts(root).edges}


def called_from(root, caller: str) -> set[str]:
    return {callee for source, callee in links(root) if source == caller}


def function(name: str) -> str:
    return f"def {name}():\n    pass\n"


@pytest.mark.parametrize("folder", ["backend/", "services/api/", "src/"])
def test_a_package_in_a_subfolder_links_like_one_at_the_top(tmp_path, folder):
    top = write_project(tmp_path / "top", PACKAGE)
    below = write_project(tmp_path / "below", {folder + name: text for name, text in PACKAGE.items()})
    prefix = "" if folder == "src/" else folder.replace("/", ".")  # src/ is left out of ids, as before
    expected = {(prefix + caller, prefix + callee) for caller, callee in links(top)}
    assert len(expected) >= 9
    assert links(below) == expected


def test_file_imports_and_calls_share_the_rule(tmp_path):
    write_project(tmp_path, {
        "one/app/__init__.py": "", "one/app/db.py": function("load"), "one/app/run.py": "from app.db import load\ndef go():\n    load()\n",
        "two/app/__init__.py": "", "two/app/db.py": function("load"), "two/app/run.py": "from app.db import load\ndef go():\n    load()\n",
        "tools/__init__.py": "", "tools/x.py": "from app.db import load\ndef go():\n    load()\n",
    })
    # Two roots side by side: each file means its own; from outside both, nothing settles it.
    assert links(tmp_path) == {("one.app.run.go", "one.app.db.load"), ("two.app.run.go", "two.app.db.load")}
    found = {(i.file, i.target) for i in project_facts(tmp_path).file_imports}
    assert found == {("one/app/run.py", "one/app/db.py"), ("two/app/run.py", "two/app/db.py")}


def test_a_package_of_another_root_is_found_when_only_one_fits(tmp_path):
    write_project(tmp_path, {
        "libs/shared/shared/__init__.py": "",
        "libs/shared/shared/db.py": function("load"),
        "services/api/main.py": "from shared.db import load\ndef go():\n    load()\n",
    })
    assert called_from(tmp_path, "services.api.main.go") == {"libs.shared.shared.db.load"}


def test_a_script_finds_the_files_next_to_it(tmp_path):
    write_project(tmp_path, {
        "tools/run.py": 'from helper import work\nfrom json import dumps\nimport time\ndef go():\n    work()\n    dumps()\n    time.sleep()\nif __name__ == "__main__":\n    go()\n',
        "tools/helper.py": function("work"),
        "tools/json.py": function("dumps"),
        "tools/time.py": function("sleep"),
        "helper.py": function("work"),
        "other/away.py": "from run import go\ndef no():\n    go()\n",
    })
    # Its own folder comes before the standard library, but not before modules built into Python.
    assert called_from(tmp_path, "tools.run.go") == {"tools.helper.work", "tools.json.dumps"}
    assert called_from(tmp_path, "other.away.no") == set()  # a script's folder is a root only for files below it


def test_folders_without_init_files(tmp_path):
    write_project(tmp_path, {
        "api/app/main.py": "from app.db import load\nfrom side import near\ndef go():\n    load()\n    near()\n",
        "api/app/db.py": function("load"),
        "api/app/side.py": function("near"),
        "api/app/config.py": function("read"),
        "api/app/use.py": "from config import read\ndef go():\n    read()\n",
        "config.py": function("read"),
    })
    assert called_from(tmp_path, "api.app.main.go") == {"api.app.db.load", "api.app.side.near"}
    assert called_from(tmp_path, "api.app.use.go") == set()  # app/config.py or the top config.py: not settled


def test_standard_library_and_installed_packages_are_not_project_files(tmp_path):
    user = "import {0}\nfrom {0} import get\ndef go():\n    {0}.get()\n    get()\n"
    write_project(tmp_path, {
        "pyproject.toml": '[project]\nname = "demo"\ndependencies = ["redis>=5", "PyYAML"]\n',
        **{f"{name}/__init__.py": function("get") for name in ("logging", "redis", "yaml", "requests", "mine")},
        **{f"use_{name}.py": user.format(name) for name in ("logging", "redis", "yaml", "requests", "mine")},
        "logging/inner.py": "from logging import get\ndef go():\n    get()\n",
    })
    facts = project_facts(tmp_path)
    found = {(e.caller.removeprefix("fn:"), e.callee.removeprefix("fn:")) for e in facts.edges}
    # A file inside the project's own `logging` package can only have been loaded as that package.
    assert found == {("use_mine.go", "mine.get"), ("logging.inner.go", "logging.get")}
    assert [(c.function, c.library) for c in facts.external_calls] == [("fn:use_requests.go", "requests")] * 2
    sites = {f.module: f.calls for f in facts.functions if f.name == "go"}
    assert [(s.via, s.targets) for s in sites["use_redis"]] == [("name", [])] * 2


def test_a_package_the_project_makes_itself_is_not_installed(tmp_path):
    write_project(tmp_path, {
        "api/pyproject.toml": '[project]\nname = "api"\ndependencies = ["shared-lib"]\n',
        "api/api/__init__.py": "",
        "api/api/main.py": "from shared_lib.db import load\ndef go():\n    load()\n",
        "shared/pyproject.toml": '[project]\nname = "shared-lib"\n',
        "shared/shared_lib/__init__.py": "",
        "shared/shared_lib/db.py": function("load"),
    })
    assert called_from(tmp_path, "api.api.main.go") == {"shared.shared_lib.db.load"}


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("pyproject.toml", '[tool.setuptools.package-dir]\n"" = "lib"\n'),
        ("pyproject.toml", '[tool.setuptools.packages.find]\nwhere = ["lib"]\n'),
        ("pyproject.toml", '[tool.pytest.ini_options]\npythonpath = "lib"\n'),
        ("pyproject.toml", '[[tool.poetry.packages]]\ninclude = "mod"\nfrom = "lib"\n'),
        ("setup.cfg", "[options]\npackage_dir =\n    = lib\n"),
        ("setup.cfg", "[options.packages.find]\nwhere = lib\n"),
        ("pytest.ini", "[pytest]\npythonpath = . lib\n"),
        ("setup.py", 'from setuptools import setup\nsetup(name="x", package_dir={"": "lib"})\n'),
    ],
)
def test_a_root_named_in_a_packaging_file(tmp_path, name, text):
    files = {"code/lib/mod.py": function("f"), "code/jobs/use.py": "from mod import f\ndef go():\n    f()\n"}
    assert called_from(write_project(tmp_path / "without", files), "code.jobs.use.go") == set()
    project = write_project(tmp_path / "with", {**files, f"code/{name}": text})
    assert called_from(project, "code.jobs.use.go") == {"code.lib.mod.f"}


def test_roots_stay_inside_the_project(tmp_path):
    write_project(tmp_path, {"outside/mod.py": function("f")})
    project = write_project(tmp_path / "p", {
        "pyproject.toml": '[tool.setuptools.packages.find]\nwhere = ["../outside", "/etc", "lib"]\n',
        "use.py": "from mod import f\ndef go():\n    f()\n",
    })
    assert links(project) == set()
    assert read_declared([""], lambda path: (project / path).read_text() if (project / path).exists() else None).roots == {"lib"}


def test_broken_packaging_files_say_nothing(tmp_path):
    bad = {"pyproject.toml": "[project\n", "setup.cfg": "no section\n", "setup.py": "def (\n", "tox.ini": "[pytest\n"}
    write_project(tmp_path, {**{f"backend/{n}": t for n, t in bad.items()}, **{f"backend/{n}": t for n, t in PACKAGE.items()}})
    assert ("backend.pkg.main.plain", "backend.pkg.util.helper") in links(tmp_path)


def test_a_chosen_folder_that_is_itself_a_package(tmp_path):
    write_project(tmp_path / "backend", PACKAGE)
    assert ("pkg.main.plain", "pkg.util.helper") in links(tmp_path / "backend" / "pkg")


def test_import_names_of_requirements():
    assert import_names('PyYAML>=6; python_version > "3"') == {"pyyaml", "yaml"}
    assert import_names("google-cloud-storage") == {"google_cloud_storage", "google"}
    assert import_names("uvicorn[standard]>=0.30") == {"uvicorn"}
    for line in ("-e ./lib", "# a note", "./lib", "git+https://example.com/x.git", ""):
        assert import_names(line) == set()
    assert import_names("shared @ git+https://example.com/x.git") == {"shared"}
