#!/usr/bin/env python3
"""Convert a trusted legacy Python config in a downstream checkout to TOML."""

import argparse
import ast
from copy import deepcopy
from datetime import date, datetime, time
import os
import re
from pathlib import Path
import runpy
import sys
import tempfile
import tomllib
from types import ModuleType

try:
    import tomlkit
except ImportError:
    tomlkit = None


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from epub_fxl_scanner.shared import evaluate_config_expression


# Options used by historical versions of 100-hocr2epub.py.
HOCR_OPTIONS = {
    "--canonical-url-base": "canonical_url_base",
    "--color-image-pages": "color_image_pages",
    "--image-format": "epub_image_format",
    "--text-format": "epub_text_format",
    "--images-directory-path": "epub_images_directory_path",
}
for field in (
    "title", "subtitle", "subject", "date", "edition", "extent", "author",
    "introducer", "contributor", "translator", "publisher", "language",
    "isbn", "cover-image", "description", "editor", "compiler",
):
    HOCR_OPTIONS[f"--doc-{field}"] = field.replace("-", "_")

HOCR_OPTIONS_DEFAULT_VALUES = {
    "epub_image_format": "avif",
    "epub_text_format": "html",
}


def read_hocr_options(path, config):
    tree = ast.parse(path.read_bytes(), filename=str(path))
    options = {}

    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
            values = statement.value
        elif isinstance(statement, ast.AugAssign) and isinstance(statement.op, ast.Add):
            targets = [statement.target]
            values = statement.value
        else:
            continue
        if not any(
            isinstance(target, ast.Name) and target.id in {"args", "todo_args"}
            for target in targets
        ) or not isinstance(values, (ast.List, ast.Tuple)):
            continue

        entries = iter(values.elts)
        for flag in entries:
            if not isinstance(flag, ast.Constant) or not isinstance(flag.value, str):
                continue
            field = HOCR_OPTIONS.get(flag.value)
            if field is None:
                continue
            value = next(entries, None)
            if value is None:
                raise ValueError(f"{path}:{flag.lineno}: missing value for {flag.value}")
            if field in config:
                continue
            try:
                entry = ast.literal_eval(value)
            except ValueError as exc:
                if field in HOCR_OPTIONS_DEFAULT_VALUES:
                    entry = HOCR_OPTIONS_DEFAULT_VALUES[field]
                else:
                    raise ValueError(
                        f"{path}:{value.lineno}: set {field} in the Python config "
                        f"to import the computed value for {flag.value}"
                    ) from exc
            options.setdefault(field, []).append(entry)

    return {
        field: values if len(values) > 1 and field in {
            "author", "editor", "compiler", "introducer", "contributor", "translator",
        } else values[-1]
        for field, values in options.items()
    }


def format_value(value, *, inline=False):
    if isinstance(value, str) and "\n" in value:
        string = tomlkit.string(value, multiline=True).as_string()
        # TOML trims the first newline and normalizes literal CRLF.
        if not string.startswith('"""\n'):
            string = '"""\n' + string[3:]
        return tomlkit.value(string.replace("\r", r"\r"))
    if isinstance(value, dict):
        table = tomlkit.inline_table() if inline or value.keys() == {"expr"} else tomlkit.table()
        for key, entry in value.items():
            if entry is not None:
                table[key] = format_value(entry, inline=inline)
        return table
    if isinstance(value, (tuple, list, range)):
        array = tomlkit.array()
        for entry in value:
            array.append(format_value(entry, inline=True))
        if not inline and any(isinstance(entry, dict) for entry in value):
            array.multiline(True)
        return array
    if isinstance(value, os.PathLike):
        value = os.fspath(value)
    return tomlkit.item(value)


def update_table(table, incoming):
    for key, value in incoming.items():
        current = table.get(key)
        try:
            if isinstance(current, (tomlkit.items.Table, tomlkit.items.InlineTable)) and isinstance(value, dict):
                update_table(current, value)
            elif isinstance(current, tomlkit.items.Array) and isinstance(value, (tuple, list, range)):
                update_array(current, value)
            else:
                inline = isinstance(table, tomlkit.items.InlineTable) or (
                    isinstance(value, dict) and key in table
                )
                replacement = format_value(value, inline=inline)
                if not same_value(current, replacement):
                    table[key] = replacement
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key}: {exc}") from exc


def same_value(current, replacement):
    if isinstance(current, tomlkit.items.Item):
        current = current.unwrap()
    replacement = replacement.unwrap()
    return type(current) is type(replacement) and current == replacement


def update_array(array, values):
    for index, value in enumerate(values):
        replacement = format_value(value, inline=True)
        if index == len(array):
            array.append(replacement)
        elif isinstance(array[index], tomlkit.items.InlineTable) and isinstance(value, dict):
            update_table(array[index], value)
        elif not same_value(array[index], replacement):
            array[index] = replacement
    del array[len(values):]


def use_commented_slots(contents, incoming):
    """Place new settings beside matching commented examples when possible."""
    existing = tomllib.loads(contents)
    for key, value in incoming.items():
        if key in existing or not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            continue
        original_table = key == "original" and isinstance(value, dict)
        slot = r"\[original\]" if original_table else rf"{key}[ \t]*="
        match = re.search(rf"^[ \t]*#[ \t]*{slot}", contents, re.MULTILINE)
        if match is None:
            continue
        addition = tomlkit.document()
        addition[key] = format_value(value, inline=isinstance(value, dict) and not original_table)
        candidate = contents[:match.start()] + tomlkit.dumps(addition) + contents[match.start():]
        try:
            parsed = tomllib.loads(candidate)
        except tomllib.TOMLDecodeError:
            continue
        # The matching comment may be inside a table or a multiline string.
        if key in parsed and {name: item for name, item in parsed.items() if name != key} == existing:
            contents = candidate
            existing = parsed
    return contents


def render_config(contents, incoming):
    # Preserve CRLF files while letting the TOML writer work with its native LF.
    newline = "\r\n" if "\r\n" in contents and "\n" not in contents.replace("\r\n", "") else "\n"
    if newline == "\r\n":
        contents = contents.replace("\r\n", "\n")
    document = tomlkit.parse(use_commented_slots(contents, incoming))
    update_table(document, incoming)
    return tomlkit.dumps(document).replace("\n", newline)


def write_config(path, contents):
    existing = path.read_bytes() if path.exists() else None
    data = contents.encode("utf-8")
    if existing == data:
        return False

    file = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(file.name)
    try:
        with file:
            file.write(data)
        if existing is not None:
            temporary.chmod(path.stat().st_mode & 0o777)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return True


class ArithmeticReferences(ast.NodeTransformer):
    def visit_Name(self, node):
        return ast.Set(elts=[node])


def preserve_templates(source, config):
    """Recover supported formulas and f-strings that match the evaluated values."""

    def escape(value):
        return re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", r"{{\1}}", value)

    def recover(node, value, available):
        if type(value) in (int, float) and isinstance(node, (ast.BinOp, ast.UnaryOp, ast.Name)):
            expression = ast.unparse(ArithmeticReferences().visit(deepcopy(node)))
            try:
                result = evaluate_config_expression(expression, available.__getitem__)
            except ValueError:
                pass
            else:
                if type(result) is type(value) and result == value:
                    return {"expr": expression}
        if isinstance(node, ast.JoinedStr) and isinstance(value, str):
            template = []
            evaluated = []
            has_reference = False
            for part in node.values:
                if isinstance(part, ast.Constant):
                    template.append(escape(part.value))
                    evaluated.append(part.value)
                elif (
                    isinstance(part, ast.FormattedValue)
                    and isinstance(part.value, ast.Name)
                    and part.conversion == -1
                    and part.format_spec is None
                    and isinstance(config.get(part.value.id), (str, bool, int, float, date, time))
                ):
                    name = part.value.id
                    template.append("{" + name + "}")
                    evaluated.append(str(config[name]))
                    has_reference = True
                else:
                    return escape(value)
            if has_reference and "".join(evaluated) == value:
                return "".join(template)
        if isinstance(value, str):
            return escape(value)
        if isinstance(value, (list, tuple)):
            if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) == len(value):
                return [recover(item, entry, available) for item, entry in zip(node.elts, value)]
            return [recover(None, entry, available) for entry in value]
        if isinstance(value, dict):
            nodes = {}
            if isinstance(node, ast.Dict):
                nodes = {
                    key.value: item for key, item in zip(node.keys, node.values)
                    if isinstance(key, ast.Constant)
                }
            return {key: recover(nodes.get(key), entry, available) for key, entry in value.items()}
        return value

    expressions = {}
    for statement in ast.parse(source.read_bytes(), filename=str(source)).body:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name):
                    expressions[target.id] = statement.value
        elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
            if statement.value is not None:
                expressions[statement.target.id] = statement.value
        elif isinstance(statement, ast.AugAssign) and isinstance(statement.target, ast.Name):
            expressions.pop(statement.target.id, None)

    recovered = {}
    for name, value in config.items():
        node = expressions.get(name)
        # A later assignment may have replaced the value originally used by this formula.
        available = {
            key: entry for key, entry in config.items()
            if key != name and (key not in expressions or node is None
                                or expressions[key].lineno < node.lineno)
        }
        recovered[name] = recover(node, value, available)
    return recovered


def import_config(directory):
    source = next(
        (path for path in (Path("config.py"), Path("000-config.py")) if path.is_file()),
        None,
    )
    if source is None:
        raise FileNotFoundError(f"{directory} has no config.py or 000-config.py")

    # Run with the downstream checkout as cwd and allow its local imports.
    sys.path[:0] = [str(directory), str(directory / "src")]
    config = {
        name: value
        for name, value in runpy.run_path(str(source)).items()
        if not name.startswith("_")
        and value is not None
        and not isinstance(value, ModuleType)
        and not callable(value)
    }
    if source.name == "000-config.py":
        # Later historical versions moved the script to bin/.
        for path in (Path("100-hocr2epub.py"), Path("bin/100-hocr2epub.py")):
            if path.is_file():
                config = read_hocr_options(path, config) | config
                break

    if "color_image_pages" in config:
        pages = config.pop("color_image_pages")
        if isinstance(pages, str):
            pages = [int(page) for page in pages.split(",") if page.strip()]
        config["color_pages"] = list(dict.fromkeys([*config.get("color_pages", []), *pages]))

    if "date" not in config and config.get("year"):
        year, month, day = (config.get(key) for key in ("year", "month", "day"))
        config["date"] = str(year)
        if month:
            config["date"] += f"-{int(month):02d}"
            if day:
                config["date"] += f"-{int(day):02d}"
    if "extent" not in config and config.get("pages"):
        config["extent"] = f"{config['pages']} pages"

    config = preserve_templates(source, config)

    original = {
        field: config.pop(f"original_{field}")
        for field in ("language", "title", "subtitle", "date", "isbn", "goodreads", "store_url")
        if f"original_{field}" in config
    }
    if original:
        config["original"] = original | config.get("original", {})

    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=Path.cwd())
    parser.add_argument("-o", "--output", type=Path, default=Path("config.toml"),
                        help="output path relative to the checkout (default: config.toml)")
    args = parser.parse_args()
    if tomlkit is None:
        parser.exit(1, "import-config.py requires tomlkit. Use nix-shell or install tomlkit.\n")
    directory = args.directory.resolve()
    template = Path(__file__).resolve().parents[1] / "config.toml"
    try:
        os.chdir(directory)
        output = args.output.resolve()
        base = next((path for path in (output, Path("config.toml"), template) if path.is_file()), None)
        contents = base.read_bytes().decode("utf-8") if base is not None else ""
        contents = render_config(contents, import_config(directory))
        tomllib.loads(contents)
        changed = write_config(output, contents)
    except (OSError, TypeError, ValueError, ImportError, SyntaxError, tomlkit.exceptions.TOMLKitError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    print(f"{'Wrote' if changed else 'Already up to date'} {output}")


if __name__ == "__main__":
    main()
