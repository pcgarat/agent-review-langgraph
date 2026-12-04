#!/usr/bin/env python3
"""Linter de migración a Ant Design v6 + colores hardcodeados.

Comprueba tres cosas sobre ficheros JS/TS/JSX/TSX/CSS de un proyecto:

1. Props eliminadas o deprecadas en antd v6 (se eliminan en v7).
2. Colores hex/rgb que no cambian con el tema (deben ser tokens o var(--ant-*)).
3. Uso de clases internas de antd en selectores CSS (frágiles entre versiones).

Los literales dentro de `theme={{ token: { ... } }}` se ignoran: ahí un color
literal es correcto.

Uso:
    python check_antd_v6.py <ruta> [<ruta> ...]
    python check_antd_v6.py src --ignore node_modules,dist

Salida: una línea por hallazgo, con código de salida 1 si hay algo.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

CODE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
STYLE_SUFFIXES = {".css", ".scss", ".less"}
SKIP_DIRS = {
    "node_modules", "dist", "build", ".git", "coverage", ".next", "out",
    ".turbo", ".vite", "vendor",
}

# (regex, mensaje, sufijos aplicables)
DEPRECATED_RULES: list[tuple[re.Pattern[str], str, set[str]]] = [
    (re.compile(r"\bdestroyOnClose\b"), "destroyOnClose -> destroyOnHidden", CODE_SUFFIXES),
    (re.compile(r"\bdestroyInactiveTabPane\b"), "destroyInactiveTabPane -> destroyOnHidden", CODE_SUFFIXES),
    (re.compile(r"\bdestroyInactivePanel\b"), "destroyInactivePanel -> destroyOnHidden", CODE_SUFFIXES),
    (re.compile(r"\bdestroyPopupOnHide\b"), "destroyPopupOnHide -> destroyOnHidden", CODE_SUFFIXES),
    (re.compile(r"\bdestroyTooltipOnHide\b"), "destroyTooltipOnHide -> destroyOnHidden", CODE_SUFFIXES),
    (re.compile(r"\bvisible=\{"), "visible -> open (Modal/Drawer/Tooltip/Popover/Dropdown)", CODE_SUFFIXES),
    (re.compile(r"\bonVisibleChange\b"), "onVisibleChange -> onOpenChange", CODE_SUFFIXES),
    (re.compile(r"\bbordered=\{"), "bordered -> variant (Input/Select/Card/Table/DatePicker...)", CODE_SUFFIXES),
    (re.compile(
        r"\b(bodyStyle|headStyle|headerStyle|footerStyle|wrapperStyle|contentStyle|maskStyle"
        r"|valueStyle|imageStyle|tooltipStyle|drawerStyle|railStyle|trackStyle|handleStyle"
        r"|popupStyle|overlayStyle|overlayInnerStyle|listStyle|operationStyle)\b"
    ), "styleXxx -> styles.<semantic>", CODE_SUFFIXES),
    (re.compile(r"\b(dropdownClassName|popupClassName|overlayClassName|dropdownStyle|maskClassName)\b"),
     "ClassName/Style de popup -> classNames.popup.root / styles.popup.root", CODE_SUFFIXES),
    (re.compile(r"\b(dropdownRender|popupVisible|dropdownVisible)\b"),
     "dropdownRender -> popupRender; visible -> open", CODE_SUFFIXES),
    (re.compile(r"\bon(Dropdown|Popup)VisibleChange\b"), "on*VisibleChange -> onOpenChange", CODE_SUFFIXES),
    (re.compile(r"\bdropdownMatchSelectWidth\b"), "dropdownMatchSelectWidth -> popupMatchSelectWidth", CODE_SUFFIXES),
    (re.compile(r"""size=["'](middle|default)["']"""), 'size="middle"|"default" -> size="medium"', CODE_SUFFIXES),
    (re.compile(r"\btabPosition\b"), "tabPosition -> tabPlacement", CODE_SUFFIXES),
    (re.compile(r"<(Tabs\.TabPane|Timeline\.Item|Breadcrumb\.Item|Breadcrumb\.Separator)\b"),
     "subcomponente -> prop items", CODE_SUFFIXES),
    (re.compile(r"<(Button|Input)\.Group\b"), "Button.Group / Input.Group -> Space.Compact", CODE_SUFFIXES),
    (re.compile(r"<Dropdown\.Button\b"), "Dropdown.Button -> Space.Compact + Dropdown + Button", CODE_SUFFIXES),
    (re.compile(r"""\bdirection=["'](vertical|horizontal)["']"""),
     "Space/Splitter/Steps direction -> orientation", CODE_SUFFIXES),
    (re.compile(r"\bsplit=\{"), "Space split -> separator", CODE_SUFFIXES),
    (re.compile(r"\bprogressDot\b"), 'progressDot -> type="dot"', CODE_SUFFIXES),
    (re.compile(r"\blabelPlacement\b"), "labelPlacement -> titlePlacement", CODE_SUFFIXES),
    (re.compile(r"<Statistic\.Countdown\b"), 'Statistic.Countdown -> Statistic.Timer type="countdown"', CODE_SUFFIXES),
    (re.compile(r"\bgapPosition\b"), "gapPosition -> gapPlacement", CODE_SUFFIXES),
    (re.compile(r"\btrailColor\b"), "trailColor -> railColor", CODE_SUFFIXES),
    (re.compile(r"\bshowArrow=\{"), "showArrow deprecado -> suffixIcon={null} para ocultarlo", CODE_SUFFIXES),
    (re.compile(r"\bmaskClosable\b"), "maskClosable -> mask.closable", CODE_SUFFIXES),
    (re.compile(r"\bexpandIconPosition\b"), "expandIconPosition -> expandIconPlacement", CODE_SUFFIXES),
    (re.compile(r"\bdotPosition\b"), "dotPosition -> dotPlacement", CODE_SUFFIXES),
    (re.compile(r"pagination=\{\{[^}]*\bposition\s*:"), "pagination.position -> pagination.placement", CODE_SUFFIXES),
    (re.compile(r"\bCollapse\.Panel\b"), "Collapse.Panel -> items", CODE_SUFFIXES),
    (re.compile(r"\bMentions\.Option\b"), "Mentions.Option -> options", CODE_SUFFIXES),
]

HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b")
RGB_RE = re.compile(r"\brgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}")
TOKEN_BLOCK_START_RE = re.compile(r"(token|components|theme)\s*:\s*\{")
INTERNAL_CLASS_RE = re.compile(r"\.ant-[a-z]+-[a-z-]+")

# Prefijos de clase donde un selector `.ant-*` es razonable (layout/root).
INTERNAL_CLASS_ALLOWED = (".ant-app", ".ant-layout")

# Comentarios o rutas donde los literales son legítimos (tokens, paletas).
ALLOWED_LINE_RE = re.compile(r"allow-color|palette|design-tokens|colors\.ts", re.IGNORECASE)


def iter_files(roots: list[Path], ignore: set[str]):
    for root in roots:
        if root.is_file():
            yield root
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            if any(part in SKIP_DIRS or part in ignore for part in path.parts):
                continue
            if path.suffix in CODE_SUFFIXES | STYLE_SUFFIXES:
                yield path


def check_file(path: Path) -> list[tuple[int, str]]:
    issues: list[tuple[int, str]] = []
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return issues

    in_token_block = False

    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "/*", "*")):
            continue

        if TOKEN_BLOCK_START_RE.search(line) and "token" in line:
            in_token_block = True
        elif in_token_block and stripped.startswith("}"):
            in_token_block = False

        for pattern, message, applies in DEPRECATED_RULES:
            if path.suffix in applies and pattern.search(line):
                issues.append((lineno, f"antd-v6: {message}"))

        if path.suffix in STYLE_SUFFIXES:
            for match in INTERNAL_CLASS_RE.finditer(line):
                cls = match.group(0)
                if cls.startswith(INTERNAL_CLASS_ALLOWED):
                    continue
                issues.append(
                    (lineno, f"css-fragil: selector interno {cls} (usa classNames/styles o tokens)")
                )

        if in_token_block or ALLOWED_LINE_RE.search(line):
            continue
        # Las reglas de styleXxx ya reportadas no deben generar ruido de color doble.
        for match in list(HEX_RE.finditer(line)) + list(RGB_RE.finditer(line)):
            issues.append(
                (lineno, f"color-hardcoded: {match.group(0)} (usa token o var(--ant-*))")
            )

    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Linter antd v6 + colores hardcodeados")
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--ignore", default="", help="directorios extra a ignorar, separados por coma")
    args = parser.parse_args()

    ignore = {p.strip() for p in args.ignore.split(",") if p.strip()}
    total = 0
    for path in iter_files(args.paths, ignore):
        for lineno, message in check_file(path):
            print(f"{path}:{lineno}: {message}")
            total += 1

    if total:
        print(f"\n{total} hallazgo(s).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
