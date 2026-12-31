"""Standalone page to edit and play a ready.js made by riff.py or live.py.

python -m audio2strudel.editor out/ready.js --engine path/to/@strudel/web/dist -o editor.html
The page embeds Strudel, which is AGPL-3.0. Keep that in mind before publishing it.
"""

import argparse
import html
import json
from pathlib import Path


def page(code, engine, title):
    live = "const byEnergy" in code
    start = code.index("await samples(")
    end = code.index("\n", start)
    bank = json.loads(code[start + 14 : end].rstrip(")").replace("'", '"'))
    text = code[:start] + "// SAMPLES\n" + code[end + 1 :]
    parts = {name.removeprefix("a2s"): 1 for name in bank}

    def data(value):
        return json.dumps(value).replace("</", "<\\/")

    out = (
        Path(__file__)
        .with_name("riff.html" if live else "editor.html")
        .read_text(encoding="utf8")
    )
    out = out.replace("TITLE", html.escape(title))
    out = out.replace(
        '<script id="source"',
        f'<script id="parts" type="application/json">{data(parts)}</script>\n'
        '<script id="source"',
    )
    out = out.replace(">SOURCE<", f">{data(text)}<")
    engine = engine.replace("</script", "<\\/script")
    out = out.replace(">ENGINE<", f">{engine}<")
    return out.replace(">BANK<", f">{data(bank)}<")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("code", type=Path)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--title")
    args = parser.parse_args()
    engine = (args.engine / "index.js").read_text(encoding="utf8")
    code = args.code.read_text(encoding="utf8")
    result = page(code, engine, args.title or args.output.stem)
    args.output.write_text(result, encoding="utf8")


if __name__ == "__main__":
    main()
