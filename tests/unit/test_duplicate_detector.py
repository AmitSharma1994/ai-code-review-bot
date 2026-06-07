"""Tests for the duplicate detector."""
from code_review_bot.analyzers import detect_duplicates


def test_duplicate_detection_finds_repeated_block():
    block = "\n".join([f"int x{i} = compute({i});" for i in range(10)])
    files = [
        ("A.java", f"public class A {{\n{block}\n}}"),
        ("B.java", f"public class B {{\n{block}\n}}"),
    ]
    issues = detect_duplicates(files, window=4)
    assert any(i.category.value == "duplicate_code" for i in issues)


def test_duplicate_detection_no_dups():
    files = [
        ("A.java", "public class A { int a; }"),
        ("B.java", "public class B { int b; }"),
    ]
    assert detect_duplicates(files, window=4) == []
