from pipeline.steps.features import build


def test_build_is_repeatable(tmp_path):
    path = tmp_path / "export.csv"
    path.write_text("tenure,churned\n1,0\n2,1\n")
    assert build(str(path), seed=7).equals(build(str(path), seed=7))
