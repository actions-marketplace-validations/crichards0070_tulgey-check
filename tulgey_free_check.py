#!/usr/bin/env python3
"""Tulgey free check: five common, costly mistakes in apps that take payments.

Usage: python3 tulgey_free_check.py [FOLDER]
Ends with 0 when none of the five were seen, 1 when at least one was, 2 when it could not run.
Nothing leaves your computer. Keys are never printed.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

SKIP_FOLDERS = {
    ".git", "node_modules", "vendor", "dist", "build", ".next", ".venv", "venv", "__pycache__",
}
TEST_FOLDERS = {"test", "tests", "__tests__", "fixtures", "examples"}
CODE = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".py", ".php", ".rb"}
MAX_BYTES = 1_000_000

ENV_FILE = re.compile(r"^\.env(\.(local|production|prod|live|development))?$")
# Names such as PASSWORD_TTL or TOKEN_LIMIT describe a secret, they don't hold one.
SETTING_START = (
    r"(?im)^[ \t]*(?:export[ \t]+)?"
    r"(?!\w*_(?:TTL|LENGTH|EXPIRY|EXPIRES\w{0,40}|TIMEOUT|ROUNDS|COUNT|LIMIT|ENABLED)[ \t]*=)"
)
PLACEHOLDER = r"your[-_ ]|your(?:api)?key|change[-_ ]?(?:me|this|in[-_ ])|xxx|true\b|false\b|<|\$|\{\{"
SECRET_LINE = re.compile(
    SETTING_START + r"(?:"
    # Secret by name, even when the name also says it is public.
    r"\w{0,80}(?:SECRET|PASSWORD|PRIVATE|SERVICE_ROLE|(?<![A-Z])PASS(?:WD|PHRASE|CODE)?(?![A-Z])|PWD)\w{0,80}"
    r"""[ \t]*=[ \t]*["']?(?!""" + PLACEHOLDER + r""")[^\s"'#]{4,}"""
    # Keys and tokens, unless the name says that they may be public.
    r"|(?!\w*(?:PUBLIC|PUBLISHABLE|(?<![A-Z])ANON|(?<![A-Z])VITE_|SITE_KEY))"
    r"\w{0,80}(?:TOKEN(?!S)|_KEY|APIKEY)\w{0,80}"
    r"""[ \t]*=[ \t]*["']?(?!""" + PLACEHOLDER + r"""|\d+["']?[ \t]*(?:$|#))[^\s"'#]{4,}"""
    r")"
)
ADDRESS_WITH_PASSWORD = re.compile(
    r"""(?im)^[ \t]*(?:export[ \t]+)?\w+[ \t]*=[ \t]*["']?[a-z][a-z0-9+.-]*://"""
    r"""[^\s:/@]*:(?![$<{]|\[?your[-_ ])[^\s@/]+@(?!localhost|127\.)"""
)
LIVE_KEYS = [
    ("Stripe live key", re.compile(r"\b[sr]k_live_[0-9A-Za-z]{16,}")),
    ("Amazon access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp_[0-9A-Za-z]{36}|github_pat_[0-9A-Za-z_]{60,})")),
    ("Private key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----(?:\s|\\n|\\r)*[A-Za-z0-9+/=]{20}")),
]
TABLE_NAME = r'(?:"?public"?\.)?"?(\w+)"?'
TABLE_CHANGE = re.compile(
    r"(?i)\bcreate\s+table\s+(?:if\s+not\s+exists\s+)?" + TABLE_NAME + r"\s*\("
    r"|\balter\s+table\s+(?:if\s+exists\s+)?(?:only\s+)?" + TABLE_NAME
    + r"\s+(enable|disable)\s+row\s+level\s+security"
    r"|\bdrop\s+table\s+(?:if\s+exists\s+)?" + TABLE_NAME + r"(?![\w.])"
)
PAID_NOTICE = re.compile(r"""["'](?:checkout\.session\.completed|payment_intent\.succeeded|invoice\.paid)["']""")
READS_REQUEST = re.compile(r"\breq(?:uest)?\.(?:body|json|text|data|get_json|get_data)\b|php://input")
CHECKS_SENDER = re.compile(r"(?i)construct_?event|createHmac|compare_digest|timingSafeEqual|hash_hmac|verify_?header")
LIST = r"\??\.(?:items|cart|lines|products)\b"
MONEY = r"(?:price|amount|cost|total|unitPrice|unit_price)\b(?!\s*\()"
BROWSER_PRICE = re.compile(
    r"""["']?\b(?:amount|unit_amount)["']?\s*[:=]\s*(?:Math\.round\(\s*)?(?:Number\(\s*)?"""
    r"""req(?:uest)?\.(?:body|query|json|form)\b(?:(?!""" + LIST + r")"
    # A list is fine when the server looks the prices up, not when it reads them from the list.
    r"|" + LIST + r"(?:\[\d+\])?\??\." + MONEY + r"|" + LIST + r"(?:(?!,\s{0,40}\w{1,40}\s{0,40}:(?![^;()]{0,120}\)\s{0,10}(?::\s{0,10}\w{1,40}\s{0,10})?(?:=>|\{)))[^;]){0,200}?\b\w+\??\." + MONEY + r")"
)
TAKES_PAYMENTS = re.compile(
    r"""(?i)stripe|paypal|braintree|razorpay|paystack|\bcharge(?:\w{0,40}(?:\.create)?\(|[^\n]{0,80}\(req(?:uest)?[,:])|/charges?["']|mollie|adyen|paddle|squareup|SquareClient"""
    r"""|["']square["']|paymentIntent|payments\.create|createPayment|unit_amount"""
)
IGNORE = "tulgey-ignore"

ADVICE = {
    "env": "Remove the file from the project, add it to .gitignore, and replace every key in it.",
    "key": "Replace the key with the company that issued it, then move it to a private setting.",
    "rules": "Turn on row-level security for the table and add a rule for who may see each row.",
    "notice": "Check the payment company's signature before you trust the message.",
    "price": "Look the price up on your server. Never take it from the customer's browser.",
}


def line_of(text, position):
    return text.count("\n", 0, position) + 1


def kept(pattern, text):
    """Matches that have no tulgey-ignore note on their line or the line above."""
    lines = text.split("\n")
    for match in pattern.finditer(text):
        line = line_of(text, match.start())
        if IGNORE not in "\n".join(lines[max(line - 2, 0) : line]):
            yield match, line


def files_in(root):
    """The files Git tracks, or every file when the folder is not a Git project."""
    try:
        listed = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True
        ).stdout
        names = [Path(os.fsdecode(name)) for name in listed.split(b"\0") if name]
    except (OSError, subprocess.CalledProcessError):
        names = []
        for folder, folders, found in os.walk(root):
            folders[:] = [name for name in folders if name not in SKIP_FOLDERS]
            names += [(Path(folder) / name).relative_to(root) for name in found]
    for name in sorted(names):
        path = root / name
        if set(name.parts) & SKIP_FOLDERS or path.is_symlink() or not path.is_file():
            continue
        if path.stat().st_size <= MAX_BYTES:
            yield name, path


def check(root):
    problems, tables, protected, read = [], {}, set(), 0
    for name, path in files_in(root):
        raw = path.read_bytes()
        if b"\0" in raw[:4096]:
            continue
        text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
        read += 1

        def report(pattern, title, advice, only_first=True):
            for _, line in kept(pattern, text):
                problems.append((name, line, title, advice))
                if only_first:
                    return

        if ENV_FILE.match(name.name):
            before = len(problems)
            title = "A settings file with passwords or keys is in the project"
            report(SECRET_LINE, title, "env")
            if len(problems) == before:
                report(ADDRESS_WITH_PASSWORD, title, "env")
        for label, pattern in LIVE_KEYS:
            report(pattern, f"{label} written in a file", "key")

        if name.suffix == ".sql" and "supabase" in name.parts:
            read_tables(name, text, tables, protected)

        if name.suffix in CODE and not set(name.parts) & TEST_FOLDERS:
            if READS_REQUEST.search(text) and not CHECKS_SENDER.search(text):
                report(PAID_NOTICE, 'A "paid" message is trusted without checking who sent it', "notice")
            if TAKES_PAYMENTS.search(text):
                report(BROWSER_PRICE, "The customer's browser decides the price", "price", only_first=False)

    for table, place in tables.items():
        if place and table not in protected:
            problems.append((*place, f'The table "{table}" has no rule for who may read it', "rules"))
    return problems, read


def read_tables(name, text, tables, protected):
    """Follow each table through the database files in order. The last change wins."""
    sql = re.sub(r"--[^\n]*", "", text)
    lines = text.split("\n")
    for match in TABLE_CHANGE.finditer(sql):
        created, changed, switch, dropped = match.groups()
        if created:
            line = line_of(sql, match.start())
            ignored = IGNORE in "\n".join(lines[max(line - 2, 0) : line])
            tables.setdefault(created.lower(), None if ignored else (name, line))
        elif dropped:
            tables.pop(dropped.lower(), None)
            protected.discard(dropped.lower())
        elif switch.lower() == "enable":
            protected.add(changed.lower())
        else:
            protected.discard(changed.lower())


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    if not root.is_dir():
        print(f"There is no folder at {root}")
        return 2
    problems, read = check(root)
    if not read:
        print("No files could be read, so nothing was checked.")
        return 2
    lines = ["Tulgey free check", ""]
    for name, line, title, advice in problems:
        lines += [f"- {title} ({name}, line {line})", f"  Fix: {ADVICE[advice]}"]
    if problems:
        lines.append("")
    count = len(problems)
    lines.append(
        f"{count} problem{'' if count == 1 else 's'} found in {read} files. "
        "This looks for five mistakes only, so a clean result does not mean the app is safe."
    )
    output = "\n".join(lines)
    print(output)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as page:
            page.write(output + "\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
