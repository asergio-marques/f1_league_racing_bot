"""The documents the withdrawn-command guards read (#594)."""
from __future__ import annotations

from tests.support.current_documents import ROOT, current_text_paths


def test_the_constitution_and_every_specification_design_file_and_end_to_end_spec_are_current():
    """A withdrawn command quoted in a specification, a design file or a manual end-to-end
    spec sends a maintainer to a command Discord no longer offers, so the guards read all
    three. They read the constitution too, which holds what stands now and no history."""
    paths = set(current_text_paths())
    live_specs = set((ROOT / "tests" / "e2e").glob("*.md"))
    design_files = set((ROOT / "docs" / "design").glob("*.md"))
    specifications = set((ROOT / "docs" / "specs").glob("*.md"))

    assert live_specs and design_files and specifications
    assert ROOT / "docs" / "constitution.md" in paths
    assert live_specs <= paths
    assert design_files <= paths
    assert specifications <= paths
    assert {path for path in paths if "specs" in path.relative_to(ROOT).parts[:1]} == set()
