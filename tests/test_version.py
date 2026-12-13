from gtnh_launcher.mc.version import compare_versions


def test_numeric_order():
    assert compare_versions("17.0", "15.0") > 0
    assert compare_versions("2.10.1", "2.2.4") > 0
    assert compare_versions("1.0", "1.0.0") < 0
    assert compare_versions("1.0", "1.0.1") < 0


def test_release_beats_prerelease():
    assert compare_versions("1.0", "1.0-beta") > 0
    assert compare_versions("2.0-beta9", "2.0") < 0


def test_leading_zeros_and_equality():
    assert compare_versions("1.07", "1.7") == 0
    assert compare_versions("3.3.3", "3.3.3") == 0


def test_build_metadata_ignored():
    assert compare_versions("1.2.3+45", "1.2.3") == 0
