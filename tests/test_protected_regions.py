from modstudio.core.protected_regions import extract_regions, merge_regions

TEMPLATE_V1 = """class A {
    void init() {
        // <protected-region id="init">
        // </protected-region>
    }
    // <protected-region id="members">
    // </protected-region>
}
"""

TEMPLATE_V2 = """class A {
    // new generated line
    void init() {
        // <protected-region id="init">
        // </protected-region>
    }
}
"""


def test_merge_keeps_user_code():
    user = TEMPLATE_V1.replace(
        '// <protected-region id="init">\n',
        '// <protected-region id="init">\n        System.out.println("hi");\n',
    )
    merged = merge_regions(TEMPLATE_V1, user)
    assert 'System.out.println("hi");' in merged
    assert extract_regions(merged)["init"].strip() == 'System.out.println("hi");'


def test_template_changes_apply_and_orphans_are_kept():
    user = TEMPLATE_V1.replace(
        '// <protected-region id="members">\n',
        '// <protected-region id="members">\n    int counter = 0;\n',
    )
    merged = merge_regions(TEMPLATE_V2, user)
    assert "// new generated line" in merged
    assert "Orphaned protected regions" in merged
    assert "int counter = 0;" in merged


def test_no_old_file():
    assert merge_regions(TEMPLATE_V1, None) == TEMPLATE_V1


def test_hash_comment_regions():
    template = "# <protected-region id=\"x\">\n# </protected-region>\n"
    old = "# <protected-region id=\"x\">\nkey=value\n# </protected-region>\n"
    assert "key=value" in merge_regions(template, old)
