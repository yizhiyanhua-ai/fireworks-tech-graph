"""PNG export regression for the default Linux CJK fallback stack (#35)."""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from png_export import export_png
from cjk_png import prepare_cairo_svg, _installed_chinese_families

DEFAULT_STACK = "'Helvetica Neue', Helvetica, Arial, 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', 'Microsoft JhengHei', 'SimHei', sans-serif"


def sample(*, selected=False):
    explicit = ' cjk' if selected else ''
    override = ' text.cjk {font-family: Noto Sans CJK SC;}' if selected else ''
    return f'''<svg xmlns="http://www.w3.org/2000/svg" data-generator="fireworks-tech-graph" width="900" height="160" viewBox="0 0 900 160">
      <style>text {{ font-family: {DEFAULT_STACK}; }} .title {{font-size: 32px; font-weight: 700;}}{override}</style>
      <rect x="0" y="0" width="900" height="160" fill="#ffffff" />
      <text x="12" y="48" class="title{explicit}">系统架构与数据处理</text>
      <text x="12" y="114" class="title">Long Latin label: pipeline / edge selection</text>
    </svg>'''


class CJKFallbackPolicyTest(unittest.TestCase):
    def apply(self, source, fonts):
        with patch("cjk_png.sys.platform", "linux"), patch("cjk_png._installed_chinese_families", return_value=fonts):
            return prepare_cairo_svg(source)

    def test_only_chinese_label_is_marked(self):
        source = sample()
        updated, warnings = self.apply(source, {"noto sans cjk sc", "microsoft yahei"})
        self.assertEqual(warnings, [])
        tree = ET.fromstring(updated)
        labels = list(tree.iter("{http://www.w3.org/2000/svg}text"))
        self.assertEqual(labels[0].get("data-fireworks-png-cjk"), "1")
        self.assertNotIn("data-fireworks-png-cjk", labels[1].attrib)
        self.assertIn("font-family: 'Noto Sans CJK SC'", updated)

    def test_missing_fonts_warns_and_preserves_input(self):
        source = sample()
        unchanged, warnings = self.apply(source, set())
        self.assertEqual(unchanged, source)
        self.assertIn("Noto Sans CJK SC", warnings[0])

    def test_keep_first_installed_family_and_custom_or_authored_css(self):
        source = sample()
        cases = [
            (source, {"helvetica neue", "noto sans cjk sc"}),
            (sample(selected=True), {"noto sans cjk sc"}),
            (source.replace(DEFAULT_STACK, "'My Custom Font', 'Noto Sans CJK SC', sans-serif"), {"noto sans cjk sc"}),
            (source.replace('data-generator="fireworks-tech-graph"', ''), {"noto sans cjk sc"}),
            (source.replace("系统架构与数据处理", "Latin only"), {"noto sans cjk sc"}),
        ]
        for original, fonts in cases:
            with self.subTest(original=original):
                self.assertEqual(self.apply(original, fonts), (original, []))

    def test_fontconfig_unavailable_does_not_break_export(self):
        with patch("cjk_png.subprocess.run", side_effect=FileNotFoundError):
            self.assertEqual(_installed_chinese_families(), set())

    def test_all_generator_defaults_are_recognized(self):
        from fireworks import _load_generator

        generator = _load_generator()
        for style in generator.STYLE_PROFILES:
            if style == 8:
                continue
            stack = str(generator.parse_style(style)[1]["font_family"])
            with self.subTest(style=style):
                updated, warnings = self.apply(sample().replace(DEFAULT_STACK, stack), {"noto sans cjk sc"})
                self.assertIn('data-fireworks-png-cjk="1"', updated)
                self.assertEqual(warnings, [])


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("fc-list") and importlib.util.find_spec("cairosvg"), "requires Linux fontconfig and CairoSVG")
class CJKPNGExportTest(unittest.TestCase):
    def test_default_cjk_uses_installed_fallback_without_changing_latin(self):
        from PIL import Image, ImageChops

        families = subprocess.run(["fc-list", ":lang=zh-cn", "family"], capture_output=True, text=True, timeout=5, check=True).stdout
        family_names = {name.strip().casefold() for line in families.splitlines() for name in line.split(",")}
        if "noto sans cjk sc" not in family_names or family_names & {"helvetica neue", "helvetica", "arial", "pingfang sc"}:
            self.skipTest("requires Noto Sans CJK SC but no earlier CJK-capable family in the default stack")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "default.svg"
            explicit = root / "expected.svg"
            original.write_text(sample(), encoding="utf-8")
            explicit.write_text(sample(selected=True), encoding="utf-8")
            for source, output in ((original, root / "default.png"), (explicit, root / "expected.png")):
                self.assertEqual(export_png(source, output, 900)["renderer"], "cairosvg")
            with Image.open(root / "default.png") as actual, Image.open(root / "expected.png") as expected:
                self.assertIsNone(ImageChops.difference(actual.convert("RGB"), expected.convert("RGB")).getbbox())
            self.assertEqual(original.read_text(encoding="utf-8"), sample())


if __name__ == "__main__":
    unittest.main()
