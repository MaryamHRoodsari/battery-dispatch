import unittest

from streamlit.testing.v1 import AppTest


class Dashboard(unittest.TestCase):
    def test_interaction(self):
        app = AppTest.from_file("app.py", default_timeout=30).run()
        self.assertFalse(app.exception)
        slider = app.slider[0]
        slider.set_value(slider.min).run()
        self.assertFalse(app.exception)
        self.assertGreaterEqual(len(app.metric), 2)
