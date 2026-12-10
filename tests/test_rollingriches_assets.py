"""Verify packaged image paths without starting the browser or desktop."""
import ast
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image


MODULE = Path(__file__).resolve().parents[1] / "rollingrichesAPI.py"
TEMPLATES = {
    "DAILY_BONUS_ICON": "daily_bonus_icon.png",
    "RR_CLAIM_TEMPLATE": "rr_claim_btn.png",
    "RR_FINAL_TEMPLATE": "rr_final_claim.png",
    "RR_POPUP_TEMPLATE": "rr_popup1.png",
    "RR_POPUPCLOSE_TEMPLATE": "rr_popup1close.png",
}


class RollingRichesAssetsTests(unittest.TestCase):
    def load_paths(self, overrides=None):
        names = {"_MODULE_DIR", "_TEMPLATE_DIR", *TEMPLATES}
        body = [
            node for node in ast.parse(MODULE.read_text()).body
            if isinstance(node, ast.FunctionDef) and node.name == "_template_path"
            or isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id in names for target in node.targets
            )
        ]
        scope = {"__file__": str(MODULE), "Path": Path, "os": os}
        with patch.dict(os.environ, overrides or {}, clear=True):
            exec(compile(ast.Module(body=body, type_ignores=[]), str(MODULE), "exec"), scope)
        return scope

    def test_bundled_pngs_use_absolute_paths_and_decode(self):
        scope = self.load_paths()
        for key, filename in TEMPLATES.items():
            with self.subTest(key=key):
                path = Path(scope[key])
                self.assertEqual(path, MODULE.parent / "assets" / "rollingriches" / filename)
                self.assertFalse((MODULE.parent / filename).exists())
                with Image.open(path) as image:
                    self.assertEqual(image.format, "PNG")
                    image.load()
                    self.assertGreater(min(image.size), 0)

    def test_legacy_override_can_find_a_moved_bundled_png(self):
        scope = self.load_paths({
            "DAILY_BONUS_ICON": "./daily_bonus_icon.png",
            "RR_POPUP_TEMPLATE": str(MODULE.parent / "rr_popup1.png"),
        })
        self.assertEqual(scope["DAILY_BONUS_ICON"], self.load_paths()["DAILY_BONUS_ICON"])
        self.assertEqual(scope["RR_POPUP_TEMPLATE"], self.load_paths()["RR_POPUP_TEMPLATE"])

    def test_explicit_paths_and_empty_override_remain_supported(self):
        with tempfile.TemporaryDirectory() as temp:
            custom = Path(temp) / "rr_claim_btn.png"
            custom.write_bytes(b"fixture")
            scope = self.load_paths({
                "RR_CLAIM_TEMPLATE": str(custom),
                "RR_FINAL_TEMPLATE": "custom/final.png",
                "RR_POPUP_TEMPLATE": "",
            })
        self.assertEqual(scope["RR_CLAIM_TEMPLATE"], str(custom))
        self.assertEqual(scope["RR_FINAL_TEMPLATE"], "custom/final.png")
        self.assertEqual(scope["RR_POPUP_TEMPLATE"], "")
