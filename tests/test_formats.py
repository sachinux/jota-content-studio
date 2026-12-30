from jota.formats import load_formats


def test_fifty_unique_formats_from_catalogue():
    f = load_formats()
    assert len(f) == 50 and f["47"] == "Open letter" and f["01"] == "Blind test"
