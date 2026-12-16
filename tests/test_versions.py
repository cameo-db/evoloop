"""The version number is written in three places, and they agree."""
import os
import re

import evoloop

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


def test_the_package_the_project_file_and_the_versions_page_give_one_version():
    declared = re.search(r'^version = "([^"]+)"', read("pyproject.toml"), re.M).group(1)
    assert evoloop.__version__ == declared
    headings = re.findall(r"^### (\d+\.\d+\.\d+)$", read("docs", "versions.md"), re.M)
    assert headings and headings[0] == declared, "docs/versions.md does not start its changes with %s" % declared
    assert headings == sorted(headings, key=lambda v: tuple(map(int, v.split("."))), reverse=True)
