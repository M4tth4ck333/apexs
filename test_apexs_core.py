from __future__ import annotations

import asyncio
import json
from pathlib import Path

import numpy as np
import pytest

from apexs.models import BasePackage, BuildSystem, GammaDOM3D, SourceType


def test_gamma_dom3d_scaling_and_validation() -> None:
    dom = GammaDOM3D(coords=np.array([2.0, -4.0, 0.0]), gamma=0.5, dom_hash="abc123")
    scaled = dom.gamma_scaled_coords()

    assert scaled.shape == (3,)
    assert np.isclose(scaled[0], np.sqrt(2.0))
    assert np.isclose(scaled[1], -2.0)
    assert scaled[2] == 0.0

    with pytest.raises(ValueError):
        GammaDOM3D(gamma=0.0)


def test_base_package_hash_vector_and_exports(tmp_path: Path) -> None:
    artifact = tmp_path / "sample.bin"
    artifact.write_bytes(b"apexs-test-payload")

    dom = GammaDOM3D(coords=np.array([1.0, 2.0, 3.0]), gamma=1.2, dom_hash="dom-hash-1")
    pkg = BasePackage(
        name="demo-pkg",
        version="0.2.0",
        source="github",
        filepath=artifact,
        build_system="cmake",
        gamma=1.2,
        dom_3d=dom,
    )
    pkg.set_metadata("repo_url", "https://example.invalid/demo-pkg.git")

    digest = asyncio.run(pkg.calculate_sha256())
    assert digest is not None and len(digest) == 64

    vec = pkg.to_vector(dims=8)
    assert vec.shape == (8,)
    assert pkg.source is SourceType.GITHUB
    assert pkg.build_system is BuildSystem.CMAKE

    json_path = tmp_path / "packages.json"
    csv_path = tmp_path / "packages.csv"

    BasePackage.export_to_json([pkg], json_path)
    BasePackage.export_to_csv([pkg], csv_path)

    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded[0]["name"] == "demo-pkg"
    assert loaded[0]["dom_3d"]["dom_hash"] == "dom-hash-1"
    assert csv_path.exists() and "demo-pkg" in csv_path.read_text(encoding="utf-8")
import csv

@classmethod
def export_to_csv(cls, packages: list["BasePackage"], filepath: Path) -> None:
    rows = [p.to_csv_dict() for p in packages]
    if not rows:
        filepath.write_text("", encoding="utf-8")
        return
    fieldnames = sorted({k for row in rows for k in row.keys()})
    with open(filepath, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
        

def test_invalid_source_raises() -> None:
    with pytest.raises(ValueError):
        BasePackage(name="bad", version="1.0.0", source="unknown-source")
