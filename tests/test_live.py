import unittest

from study.live_grader import grade


class LiveGrader(unittest.TestCase):
    def test_positive_controls(self):
        controls = {
            "heading": "return elem.tag.lower() in ['h1','h2','h3','h4','h5','h6']",
            "base64": "return base64.urlsafe_b64encode(data).decode('ascii')",
            "project": "return re.sub('[-_.]+','-',name.strip()).lower()",
            "distribution": "return re.sub('[^A-Za-z0-9.]+','-',name).strip('-')",
            "directory": "return normalize_relative_path(path) + os.sep if path else ''",
            "caption": r"""return '<figcaption>' + text + '</figcaption>\n' if text.strip() else ''""",
            "date": "return formatdate(calendar.timegm(dt.timetuple()),usegmt=True)",
            "tabs": "return _text_width(RE_ANSI.sub('', data).expandtabs(4))",
        }
        for name, cmd in controls.items():
            with self.subTest(name=name):
                self.assertTrue(grade(name, cmd)["success"])
                self.assertFalse(grade(name, "return 1")["success"])

    def test_unsupported_expression_rejected(self):
        for stmt in ["return dir()", "return (1).__class__", "return open('forbidden')",
                     "return 1; print('extra')", "return unknown"]:
            self.assertTrue(grade("heading", stmt)["rejected"])
