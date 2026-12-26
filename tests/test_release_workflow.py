"""Regression coverage for Marketplace release-asset packaging."""

# ruff: noqa: INP001, S603, S607

import json
import os
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest
import yaml


@pytest.mark.parametrize("has_version", [True, False])
def test_release_body_always_includes_support_links_and_generated_notes(
    tmp_path: Path, *, has_version: bool
) -> None:
    """Run the workflow scripts with and without a matching curated section."""
    repository = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load(
        (repository / ".github/workflows/tag-and-release.yaml").read_text(
            encoding="utf-8"
        )
    )
    steps = workflow["jobs"]["tag-and-release"]["steps"]
    extract = next(
        step
        for step in steps
        if step.get("name") == "Extract version section from RELEASE_NOTES.md"
    )
    build = next(
        step for step in steps if step.get("name") == "Build final release notes"
    )
    section = "## Version 1.2.3 (2026-01-01)\n\nCurated changes\n\n"
    (tmp_path / "RELEASE_NOTES.md").write_text(
        (section if has_version else "")
        + "## Version 1.2.30 (2026-01-01)\n\nWrong version\n",
        encoding="utf-8",
    )
    (tmp_path / "generated_notes.md").write_text(
        "Generated changes\n", encoding="utf-8"
    )
    github_env = tmp_path / "github_env"
    env = {
        **os.environ,
        "VERSION": "1.2.3",
        "GITHUB_ENV": str(github_env),
        "MIN_HA_VERSION": "2026.12.2",
    }
    subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", extract["run"]],
        cwd=tmp_path,
        env=env,
        check=True,
    )
    env["HAS_CURATED_NOTES"] = (
        github_env.read_text(encoding="utf-8").strip().split("=")[1]
    )
    assert env["HAS_CURATED_NOTES"] == ("true" if has_version else "false")
    subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", build["run"]],
        cwd=tmp_path,
        env=env,
        check=True,
    )
    body = (tmp_path / "release_body.md").read_text(encoding="utf-8")
    assert ("Curated changes" in body) is has_version
    assert "Wrong version" not in body
    assert "Generated changes" in body
    assert "**Minimum HA Version**: 2026.12.2" in body
    assert (
        "[Give the project a GitHub star](https://github.com/thecem/octopus_germany)"
        in body
    )
    assert body.count("https://github.com/sponsors/thecem") == 1
    assert body.count("https://ko-fi.com/K3K71LPRM2") == 1


def test_marketplace_release_archive_contains_only_tracked_integration_files(
    tmp_path: Path,
) -> None:
    """Execute the release build and verify Marketplace's expected ZIP layout."""
    repository = Path(__file__).resolve().parents[1]
    metadata = json.loads((repository / "hacs.json").read_text(encoding="utf-8"))
    workflow = yaml.safe_load(
        (repository / ".github/workflows/tag-and-release.yaml").read_text(
            encoding="utf-8"
        )
    )
    steps = workflow["jobs"]["tag-and-release"]["steps"]
    build = next(
        step
        for step in steps
        if step.get("name") == "Build integration release archive"
    )
    release = next(
        step for step in steps if step.get("name") == "Create GitHub Release"
    )
    assert metadata["zip_release"] is True
    assert metadata["filename"] == "octopus_germany.zip"
    assert not metadata.get("content_in_root", False)
    assert build["if"] == release["if"] == "env.EXISTS == 'false'"
    assert release["with"]["files"] == "${{ runner.temp }}/octopus_germany.zip"
    assert release["with"]["fail_on_unmatched_files"] is True
    assert release["with"]["body_path"] == "release_body.md"

    subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", build["run"]],
        cwd=repository,
        env={**os.environ, "RUNNER_TEMP": str(tmp_path)},
        check=True,
    )
    tracked = subprocess.check_output(
        [
            "git",
            "ls-tree",
            "-r",
            "--name-only",
            "HEAD:custom_components/octopus_germany",
        ],
        cwd=repository,
        text=True,
    ).splitlines()
    with ZipFile(tmp_path / metadata["filename"]) as archive:
        files = {entry.filename for entry in archive.infolist() if not entry.is_dir()}
        assert files == set(tracked)
        assert {
            "manifest.json",
            "__init__.py",
            "brand/icon.png",
            "brand/icon@2x.png",
        } <= files
        assert all(
            not Path(name).is_absolute() and ".." not in Path(name).parts
            for name in archive.namelist()
        )
        assert json.loads(archive.read("manifest.json"))["domain"] == "octopus_germany"
        assert archive.testzip() is None
