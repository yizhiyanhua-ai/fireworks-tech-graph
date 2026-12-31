"""Conservative Linux CairoSVG fallback for generator-backed Chinese labels.

CairoSVG's toy text API selects only the first family in a CSS stack. Work
on the raster copy, and leave authored/overridden fonts and the source SVG
alone. The known lists mirror the generator's default font_family values.
"""
from __future__ import annotations

import re
import subprocess
import sys
import xml.etree.ElementTree as ET

_DEFAULT_STACKS = (
    "'Helvetica Neue', Helvetica, Arial, 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', 'Microsoft JhengHei', 'SimHei', sans-serif",
    "'SF Mono', 'Fira Code', Menlo, 'Noto Sans CJK SC', 'Microsoft YaHei', 'SimHei', monospace",
    "'SF Mono', 'Fira Code', Menlo, 'Noto Sans CJK SC', 'Microsoft YaHei', monospace",
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', 'Microsoft JhengHei', 'SimHei', sans-serif",
    "'Avenir Next', Avenir, 'Segoe UI', 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif",
    "Inter, 'Helvetica Neue', 'Segoe UI', 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif",
)
_FONT_DECL = re.compile(r"\bfont(?:-family)?\s*:", re.I)
_DEFAULT_RULE = re.compile(r"(?:^|})\s*text\s*\{\s*font-family\s*:\s*([^;{}]+);\s*\}", re.I)
_HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
_MARKER = "data-fireworks-png-cjk"


def _families(stack: str) -> tuple[str, ...]:
    return tuple(part.strip().strip("\"'") for part in stack.split(","))


def _installed_chinese_families() -> set[str]:
    """Use actual fontconfig matches, not fc-match's last-resort substitute."""
    try:
        result = subprocess.run(["fc-list", ":lang=zh-cn", "family"],
                                capture_output=True, text=True, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {family.strip().casefold() for line in result.stdout.splitlines()
            for family in line.split(",") if family.strip()}


def prepare_cairo_svg(source: str) -> tuple[str, list[str]]:
    """Return a raster-only copy and any fallback warning for a sanitized SVG."""
    if not sys.platform.startswith("linux") or not _HAN.search(source):
        return source, []
    root = ET.fromstring(source)
    if root.get("data-generator") != "fireworks-tech-graph":
        return source, []
    elements = list(root.iter())
    if any("font-family" in element.attrib or "font" in element.attrib
           or _MARKER in element.attrib or _FONT_DECL.search(element.get("style", ""))
           for element in elements):
        return source, []
    style_nodes = [element for element in elements if element.tag.rsplit("}", 1)[-1] == "style"]
    # The generator uses exactly one unqualified text font rule. Do not try to
    # interpret other CSS cascades or change a deliberate font override.
    if sum(len(_FONT_DECL.findall(element.text or "")) for element in style_nodes) != 1:
        return source, []
    for style in style_nodes:
        match = _DEFAULT_RULE.search(style.text or "")
        if match:
            break
    else:
        return source, []
    requested = _families(match.group(1))
    if requested not in {_families(stack) for stack in _DEFAULT_STACKS}:
        return source, []
    labels = [element for element in elements if element.tag.rsplit("}", 1)[-1] == "text"
              and _HAN.search("".join(element.itertext()))]
    if not labels:
        return source, []
    installed = _installed_chinese_families()
    selected = next((name for name in requested if name.casefold() in installed), None)
    if selected is None:
        return source, ["CairoSVG: no installed Chinese font from the default stack; install Noto Sans CJK SC or use Chromium export"]
    if selected == requested[0]:
        return source, []
    for label in labels:
        label.set(_MARKER, "1")
    # `selected` is drawn exclusively from the known literal stacks above.
    # The more-specific rule changes only these labels, not Latin-only text.
    style.text = (style.text or "") + f"\ntext[{_MARKER}=\"1\"] {{ font-family: '{selected}'; }}\n"
    return ET.tostring(root, encoding="unicode"), []
