"""Builds the site's subpages from index.html and the Markdown files, then checks every local link.

Run after editing any of them: python docs/build.py  (needs Node for `npx marked`).
"""
import html
import posixpath
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DOCS = Path(__file__).parent
ROOT = DOCS.parent
SITE = "https://get-slipstream.vercel.app/"
REPO = "https://github.com/mugenkyou/Slipstream"


def read(path):
    return path.read_text(encoding="utf-8")


def write(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")


# page: (title, description, homepage section id)
SECTIONS = {
    "features": ("Features: control your Windows PC by voice or text", "Open apps, arrange windows, search and set reminders by typing or talking. See what Slipstream does on your Windows PC, and what needs an AI key.", "benefits"),
    "how-it-works": ("How it works", "From one sentence to done, in four steps.", "how"),
    "companion": ("The companion", "Dart shows you what Slipstream is doing.", "companion"),
    "use-cases": ("Use cases", "What you can ask Slipstream to do.", "use-cases"),
    "safety": ("Control and privacy", "How Slipstream asks first, stops, and handles your data.", "safety"),
    "compare": ("Skydive for Windows: how to get it, and a free alternative", "OpenAI Skydive is on Windows, inside the ChatGPT app. See who can use it, and how Slipstream, a free and open-source alternative, compares.", "compare"),
    "faq": ("FAQ", "Questions about Slipstream, answered.", "faq"),
    "android": ("Android companion", "The optional Android companion to Slipstream for Windows.", "android"),
    "install": ("Download for Windows", "Download Slipstream free for Windows 11, 64-bit: installer, portable ZIP and checksums. No account or API key needed to start. Early Ubuntu version too.", "install"),
}
# page: (title, description, Markdown source relative to the repository root)
MARKDOWN = {
    "windows": ("Windows guide", "Install, run, fix and remove Slipstream on Windows.", "docs/WINDOWS.md"),
    "architecture": ("Architecture", "A map of the Slipstream code.", "docs/ARCHITECTURE.md"),
    "overview": ("Overview", "What Slipstream is and how one request flows.", "docs/OVERVIEW.md"),
}
PAGE_FOR_SOURCE = {source: f"{name}.html" for name, (_, _, source) in MARKDOWN.items()}
PAGE_FOR_SOURCE |= {"docs/FAQ.md": "faq.html", "AGENTS.md": "contributing.html", "LICENSE": "license.html"}

index = read(DOCS / "index.html")


def between(start, end):
    i = index.index(start)
    return index[i:index.index(end, i) + len(end)]


header = between('<header class="nav">', "</header>")
footer = between('<footer class="foot">', "</footer>")
script = between("<script>\nconst still", "</script>")  # not the analytics one in the head
assert "addEventListener" in script, "subpages would ship without the site script"


def page(name, title, description, body):
    head = index[:index.index("</head>")]
    head = re.sub(r'<script type="application/ld\+json">.*?</script>\n', "", head, flags=re.S)
    full = f"{title} | Slipstream"
    head = re.sub(r"<title>.*?</title>", lambda _: f"<title>{full}</title>", head)
    for attr, value in (('name="description"', description), ('property="og:title"', full),
                        ('property="og:description"', description), ('property="og:url"', f"{SITE}{name}.html")):
        head = re.sub(f'<meta {attr} content="[^"]*">', lambda _: f'<meta {attr} content="{value}">', head)
    head = re.sub(r'<link rel="canonical"[^>]*>', f'<link rel="canonical" href="{SITE}{name}.html">', head)
    write(DOCS / f"{name}.html", f"""{head}</head>
<body>
<a class="skip" href="#main">Skip to content</a>

{header}

<main id="main" class="frame">
{body}
</main>

{footer}

{script}
</body>
</html>
""")


def section(name, section_id):
    found = re.search(rf'<section class="sec[^"]*" id="{section_id}">.*?</section>', index, re.S).group()
    # the first heading of a standalone page is its h1
    found = re.sub(r"<h2([^>]*)>(.*?)</h2>", r"<h1\1>\2</h1>", found, count=1, flags=re.S)
    pages = {s: f"{n}.html" for n, (_, _, s) in SECTIONS.items()}

    def retarget(match):
        anchor = match.group(1)
        return f'href="{pages[anchor]}"' if anchor in pages and anchor != section_id else match.group()

    return re.sub(r'href="#([\w-]+)"', retarget, found)


# Only on compare.html: answers "skydive for windows" before the comparison.
SKYDIVE = """<article class="sec doc">
<h1>Skydive for Windows, and a free alternative</h1>
<p><b>Yes, OpenAI Skydive works on Windows.</b> It has been part of the ChatGPT desktop app for Windows <a href="https://openai.com/index/meet-skydive/">since 18 December 2026</a>. Slipstream is a different app: a free, open-source agent for Windows, not made by or affiliated with OpenAI.</p>
<h2>How to get OpenAI Skydive on Windows</h2>
<ol>
<li>Install or update the ChatGPT desktop app. If it came from the Microsoft Store, check for updates there.</li>
<li>Open ChatGPT and choose <b>Skydive</b> at the bottom of the sidebar.</li>
</ol>
<p>You need a plan that includes it. According to <a href="https://help.openai.com/articles/20001745">OpenAI’s help page</a>, Pro plans do, except in the European Economic Area, the UK and Switzerland, and so do Premium seats in ChatGPT Business. Plus (outside those regions) and Business Standard can try it for up to 60 minutes a week until 2 January 2027.</p>
<h2>Which one should you pick?</h2>
<ul>
<li><b>Pick Skydive</b> if you already pay for a plan that includes it, or you mostly need clicking and typing inside apps. That part of Slipstream is early.</li>
<li><b>Pick Slipstream</b> if you want something free and open source, with your choice of AI model, or you mainly want to open and arrange apps by typing or talking. Those commands need no account or key. <a href="install.html">Download Slipstream for Windows</a>.</li>
</ul>
</article>
"""


def link(url, source):
    """A link written in a repository file, as it should appear on the site."""
    if re.match(r"[a-z]+:|#", url):
        return url
    path, _, fragment = url.partition("#")
    target = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    if not (ROOT / target).exists():  # OVERVIEW.md writes its links from the repository root
        target = posixpath.normpath(path)
    if target in PAGE_FOR_SOURCE:
        out = PAGE_FOR_SOURCE[target]
    elif target.startswith("docs/") and (ROOT / target).is_file() and not target.endswith(".md"):
        out = target[len("docs/"):]
    else:
        out = f"{REPO}/{'tree' if (ROOT / target).is_dir() else 'blob'}/main/{target}"
    return out + ("#" + fragment if fragment else "")


def slug(heading):
    return re.sub(r"[^\w\- ]", "", html.unescape(re.sub(r"<[^>]+>", "", heading)).lower()).replace(" ", "-")


def markdown(text, source):
    out = subprocess.run([shutil.which("npx"), "--yes", "--prefer-offline", "marked@15", "--gfm"], input=text,
                         capture_output=True, encoding="utf-8", check=True).stdout
    out = re.sub(r"<h([1-6])>(.*?)</h\1>", lambda m: f'<h{m[1]} id="{slug(m[2])}">{m[2]}</h{m[1]}>', out)
    out = re.sub(r'(href|src)="([^"]*)"', lambda m: f'{m[1]}="{link(m[2], source)}"', out)
    return out.replace("<table>", '<div class="scroll"><table>').replace("</table>", "</table></div>")


def doc(body):
    return f'<article class="sec doc">\n{body}</article>'


for name, (title, description, section_id) in SECTIONS.items():
    body = section(name, section_id)
    if name == "compare":  # its own h1 comes first
        body = SKYDIVE + body.replace("<h1", "<h2").replace("</h1>", "</h2>")
    page(name, title, description, body)

agents = read(ROOT / "AGENTS.md")
notes = agents[agents.index("## 8. Working notes"):].split("\n", 1)[1]
contributing = f"""# Contributing notes

Run the tests from `backend/` with `python -m pytest -q tests`. They run with every credential blanked.

{notes}

The full setup and architecture guide is [AGENTS.md]({REPO}/blob/main/AGENTS.md).
"""

MARKDOWN_PAGES = MARKDOWN | {"contributing": ("Contributing notes", "How to work on Slipstream.", "CONTRIBUTING.md")}
texts = [contributing if n == "contributing" else read(ROOT / src) for n, (_, _, src) in MARKDOWN_PAGES.items()]
with ThreadPoolExecutor() as pool:  # each npx start takes seconds
    rendered = pool.map(markdown, texts, [src for _, _, src in MARKDOWN_PAGES.values()])
    for (name, (title, description, _)), body in zip(MARKDOWN_PAGES.items(), rendered):
        page(name, title, description, doc(body))

page("license", "License", "Slipstream is MIT licensed.",
     doc(f'<h1>License</h1>\n<pre>{html.escape(read(ROOT / "LICENSE"))}</pre>\n'))

names = [*SECTIONS, *MARKDOWN_PAGES, "license"]
urls = "".join(f"  <url><loc>{SITE}{n}</loc></url>\n" for n in ["", *(f"{n}.html" for n in names)])
write(DOCS / "sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
      f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n')

# self-check: every local link and #fragment on every page resolves
broken = []
pages = {n: read(DOCS / n) for n in ["index.html", *(f"{n}.html" for n in names)]}
for name, text in pages.items():
    for url in re.findall(r'(?:href|src|srcset)="([^"]*)"', re.sub(r"<script.*?</script>", "", text, flags=re.S)):
        if re.match(r"[a-z]+:", url):
            if f"{REPO}/blob/main/docs/" in url:
                broken.append(f"{name}: still goes to GitHub: {url}")
            continue
        path, _, fragment = url.partition("#")
        target = name if not path else "index.html" if path == "./" else path
        if not (DOCS / target).is_file() or fragment and f'id="{fragment}"' not in pages.get(target, ""):
            broken.append(f"{name}: {url}")
assert not broken, "\n".join(broken)
print(f"built {len(names)} pages, all local links resolve")
