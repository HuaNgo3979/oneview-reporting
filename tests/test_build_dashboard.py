"""Unit tests for oneview/build_dashboard.py: value formatting, template injection, banner,
and the serializer round trip on the real template with the tiny invented fixture."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from oneview import build_dashboard as bd  # noqa: E402
from oneview import build_data  # noqa: E402

MINI = ROOT / "tests" / "fixtures" / "build" / "mini"
TEMPLATE = ROOT / "dashboard" / "template.html"


class TestFormatValue(unittest.TestCase):
    def test_scalars(self):
        self.assertEqual(bd.format_value(42, None), "42")
        self.assertEqual(bd.format_value(0.07, None), "0.07")
        self.assertEqual(bd.format_value(None, None), "null")
        self.assertEqual(bd.format_value("Türkiye \u2014 1", None), '"Türkiye \u2014 1"')   # non-ASCII kept
        self.assertEqual(bd.format_value("a</script>b", None), '"a<\\/script>b"')
        # '<!--<script>' inside a script would otherwise swallow the next </script>
        self.assertEqual(bd.format_value("x <!--<script> y", None), '"x \\u003c!--<script> y"')
        self.assertEqual(json.loads(bd.format_value("x <!--<script> y", None)), "x <!--<script> y")

    def test_fixed_decimals_apply_to_floats_only(self):
        self.assertEqual(bd.format_value(8.7, "fixed 2"), "8.70")
        self.assertEqual(bd.format_value(38.0, "fixed 1"), "38.0")
        self.assertEqual(bd.format_value(7, "fixed 2"), "7")
        self.assertEqual(bd.format_value([1.1, None, 2], "list fixed 2"), "[1.10,null,2]")

    def test_lists_and_objects(self):
        self.assertEqual(bd.format_value(["1 Jul", "2 Jul"], "list spaced"), '["1 Jul", "2 Jul"]')
        self.assertEqual(bd.format_value([0.1234, None, 0.0], "list"), "[0.1234,null,0.0]")
        self.assertEqual(bd.format_value({"Mon": 1, "Tue": 2}, "obj"), "{Mon:1,Tue:2}")
        self.assertEqual(bd.format_value({"Mon": 1}, "obj padded"), "{ Mon:1 }")
        self.assertEqual(bd.format_value({"a-b": 1}, "obj"), '{"a-b":1}')
        self.assertEqual(bd.format_value({"a": [1, "x"]}, "json"), '{"a":[1,"x"]}')

    def test_rows_wrap_and_align(self):
        rows = [["A", 1, 0.5], ["B", 2, 1.25], ["C", 3, 2.0]]
        self.assertEqual(bd.format_value(rows, "rows fixed 2"), '[ ["A",1,0.50],["B",2,1.25],["C",3,2.00] ]')
        self.assertEqual(bd.format_value(rows, "rows 2 fixed 1", column=4),
                         '[ ["A",1,0.5],["B",2,1.2],\n      ["C",3,2.0] ]')
        # the last group size repeats; nested lists are written compactly
        self.assertEqual(bd.format_value([["M", [1.0]], ["T", [2.0]], ["W", [3.0]]], "rows 1 2 fixed 1"),
                         '[ ["M",[1.0]],\n  ["T",[2.0]],["W",[3.0]] ]')
        self.assertEqual(bd.format_value([], "rows 3"), "[]")

    def test_unknown_format_word(self):
        with self.assertRaises(ValueError):
            bd.format_value(1, "fancy")


class TestRender(unittest.TestCase):
    DATA = {"DATA": {"n": 5, "rate": 2.5, "dow": {"Mon": 1, "Tue": 2}, "rows": [["x", 1], ["y", 2], ["z", 3]]},
            "CAMPAIGN_DB": {"c": [["1", "näme"]]}}

    def test_placeholders_comments_and_column(self):
        tpl = ("<body>\n{{# a template note, dropped with its line }}\n"
               "var CAMPAIGN_DB={{CAMPAIGN_DB | json}};\n"
               "var DATA = { n:{{DATA.n}}, rate:{{ DATA.rate | fixed 2 }}, dow:{{DATA.dow | obj}},\n"
               "  rows:{{DATA.rows | rows 2}} };\n")
        self.assertEqual(bd.render(self.DATA, tpl),
                         '<body>\nvar CAMPAIGN_DB={"c":[["1","näme"]]};\n'
                         "var DATA = { n:5, rate:2.50, dow:{Mon:1,Tue:2},\n"
                         '  rows:[ ["x",1],["y",2],\n         ["z",3] ] };\n')   # 7 + 2 spaces

    def test_missing_path_and_malformed_marker(self):
        with self.assertRaises(KeyError):
            bd.render(self.DATA, "{{DATA.nope}}")
        with self.assertRaises(ValueError):
            bd.render(self.DATA, "{{DATA.n}} and {{ 1bad }}")

    def test_banner_injected_after_body(self):
        page = bd.render(self.DATA, '<html><body class="x">\n<p>{{DATA.n}}</p></body></html>', banner="Fake & <data>")
        self.assertTrue(page.startswith('<html><body class="x">\n<div id="ov-sample-banner" role="note" style="'))
        self.assertIn(">Fake &amp; &lt;data&gt;</div>\n<p>5</p>", page)
        self.assertEqual(page.count("ov-sample-banner"), 1)
        with self.assertRaises(ValueError):
            bd.inject_banner("<p>no body</p>", "x")

    def test_js_literal_reader(self):
        src = '{ a:1, "b c":[1.50,null,true], /* note */ d:{ e:"x\\"y" }, // tail\n f:-2e3 }'
        self.assertEqual(bd.parse_js_literal(src), {"a": 1, "b c": [1.5, None, True], "d": {"e": 'x"y'}, "f": -2000.0})


class TestTemplate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.obj = build_data.build(MINI / "exports", MINI / "ref")
        cls.text = TEMPLATE.read_text(encoding="utf-8")

    def test_template_has_both_blocks(self):
        self.assertIn("var CAMPAIGN_DB={{CAMPAIGN_DB | json}};", self.text)
        self.assertIn("var DATA = {\n  range: {{DATA.range}},", self.text)
        self.assertNotIn("var CAMPAIGN_DB={\"", self.text)   # no data left in the template

    def test_round_trip_on_fixture(self):
        page = bd.render(self.obj, self.text)
        self.assertNotIn("{{", page)
        back = bd.read_embedded(page)
        self.assertEqual(back["CAMPAIGN_DB"], self.obj["CAMPAIGN_DB"])
        self.assertEqual(back["DATA"], self.obj["DATA"])   # 25.15 == 25.15, 4.0 == 4.00, ...

    def test_build_writes_deterministic_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_json = Path(tmp) / "d.json"
            build_data.write(self.obj, data_json)
            a = bd.build(data_json, TEMPLATE, Path(tmp) / "a" / "dash.html", banner=bd.SAMPLE_BANNER)
            b = bd.build(data_json, TEMPLATE, Path(tmp) / "b.html", banner=bd.SAMPLE_BANNER)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            self.assertIn(b"Synthetic sample data", a.read_bytes())
            self.assertEqual(json.loads(data_json.read_text(encoding="utf-8")), self.obj)


if __name__ == "__main__":
    unittest.main()
