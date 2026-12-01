import os
import tempfile
import unittest
from datetime import date
from unittest import mock

import cli
from expiryguard.database import PharmacyDB

try:
    import tkinter
    import gui
    root = tkinter.Tk()
    root.destroy()
except Exception:
    gui = None


@unittest.skipIf(gui is None, "Tkinter or a screen is not available")
class TestGui(unittest.TestCase):
    def setUp(self):
        path = os.path.join(tempfile.mkdtemp(), "gui.db")
        cli.main(["demo", "--db", path])
        self.root = tkinter.Tk()
        self.db = PharmacyDB(path)
        self.app = gui.App(self.root, self.db, date.today())
        self.app.medicine_choice.set("Parasetamol 500mg 20 tb")
        self.app.show_medicine()

    def tearDown(self):
        self.root.destroy()
        self.db.close()

    def test_sell_shows_alert(self):
        self.app.sell_qty.insert(0, "16")
        with mock.patch.object(gui.messagebox, "showwarning") as warning:
            self.app.on_sell()
        self.assertIn("14 from lot A2231, 2 from lot A2310", self.app.status.cget("text"))
        self.assertIn("38 sellable boxes left", warning.call_args[0][1])

    def test_bad_input_is_a_message_not_a_crash(self):
        for qty in ["60", "-5", ""]:
            self.app.sell_qty.delete(0, "end")
            self.app.sell_qty.insert(0, qty)
            with mock.patch.object(gui.messagebox, "showerror") as error:
                self.app.on_sell()
            self.assertTrue(error.called)
        self.assertEqual(self.db.lots("8690000000012")[0].qty, 14)

    def test_receive(self):
        self.app.receive_lot.set("A2501")
        self.app.receive_expiry.insert(0, "2030-06-30")
        self.app.receive_qty.insert(0, "30")
        self.app.on_receive()
        self.assertIn("Received 30 boxes of lot A2501", self.app.status.cget("text"))


if __name__ == "__main__":
    unittest.main()
