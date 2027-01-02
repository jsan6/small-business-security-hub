"""The server's texts, its emails and the help pages keep to docs/voice.md.

The table of words we don't use in that guide is the rule: this test reads it.
The pages' own texts are read by frontend/tests/voice.test.ts."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TABLE = (ROOT / "docs/voice.md").read_text().split("## Words we don't use")[1]
WORDS = [
    word.strip()
    for line in TABLE.splitlines() if line.startswith("| ") and not line.startswith("| Not this")
    for word in line.split("|")[1].split(",")
]
PATTERN = re.compile(r"(?<![\w-])(" + "|".join(re.escape(word).replace("'", "['’]") for word in WORDS) + r")(?![\w-])", re.I)

# Places that need such a word, with the reason.
NEEDED = {
    "app/mobile_checks.py": ["Software Update says it's up to date"],  # the words on an iPhone
}
# Run by hand once, long ago, on a database: table names, not words for people.
NOT_FOR_PEOPLE = {"migrate_assets.py"}
# A page's name inside the code. People read the one in frontend/src/utils/menuWords.ts.
INSIDE = {"Security Assessments", "Risk Register", "Asset Inventory", "Remediation"}


def texts(source: str) -> list[tuple[int, str]]:
    """Every piece of text with a space in it, without the docstrings: one word alone is the code talking to itself."""
    tree = ast.parse(source)
    skip, found = set(), []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            first = node.body[0] if node.body else None
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                skip.add(id(first.value))
        if isinstance(node, ast.JoinedStr):
            skip.update(id(part) for part in node.values)
            found.append((node.lineno, "…".join(part.value if isinstance(part, ast.Constant) else "" for part in node.values)))
    found += [(node.lineno, node.value) for node in ast.walk(tree)
              if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip]
    return [(line, " ".join(text.split())) for line, text in found if " " in text.strip() and text.strip() not in INSIDE]


def test_the_servers_texts_and_emails():
    found, seen = [], 0
    for path in sorted((ROOT / "backend/app").glob("*.py")):
        if path.name in NOT_FOR_PEOPLE:
            continue
        for line, text in texts(path.read_text()):
            seen += 1
            rest = text
            for allowed in NEEDED.get(f"app/{path.name}", []):
                rest = rest.replace(allowed, "")
            if hit := PATTERN.search(rest):
                found.append(f"{path.name}:{line}: “{hit[0]}” in: {text}")
    assert seen > 1000, "the texts are found"
    assert found == []


def test_a_page_is_called_what_its_called_in_the_menu():
    old = re.compile(r"Devices page|\b([Oo]pen|[Oo]n|[Uu]nder) Devices\b|Asset Inventory|Risk Register|Security Assessments|Remediation page|Audit Log\b")
    said = [(path.name, line, text) for path in sorted((ROOT / "backend/app").glob("*.py")) for line, text in texts(path.read_text())]
    said += [(page.name, 0, page.read_text()) for page in sorted((ROOT / "docs/help").glob("*.md"))]
    assert [one for one in said if old.search(one[2])] == []


def test_every_exception_is_still_needed():
    for name, allowed in NEEDED.items():
        said = [text for _, text in texts((ROOT / "backend" / name).read_text())]
        assert all(any(one in text for text in said) for one in allowed)


def test_the_help_pages():
    pages = sorted((ROOT / "docs/help").glob("*.md"))
    assert len(pages) >= 18
    found = [f"{page.name}:{number}: {line}" for page in pages
             for number, line in enumerate(page.read_text().splitlines(), 1) if PATTERN.search(line)]
    assert found == []


def test_it_notices_a_banned_word():
    said = texts('def f(n):\n    """Assets: a docstring."""\n    key = "asset"\n    return f"{n} assets left", "You cannot do that", "All fine here"\n')
    assert [text for _, text in said if PATTERN.search(text)] == ["… assets left", "You cannot do that"]
