import unittest

import callyzer_verify as cv


class T(unittest.TestCase):
    def test_secs(self):
        self.assertEqual(cv.secs("2h 12m 13s"), 7933)
        self.assertEqual(cv.secs("0h 0m 1s"), 1)
        self.assertEqual(cv.secs(""), 0)
        self.assertEqual(cv.secs("-"), 0)

    def test_split_employee(self):
        self.assertEqual(cv.split_employee("Sourav Kumar (+91-7060162221)"), ("Sourav Kumar", "+917060162221"))
        self.assertEqual(cv.split_employee("shivam(+91-8679040226)"), ("shivam", "+918679040226"))
        self.assertEqual(cv.split_employee("NoNumber"), ("NoNumber", ""))

    def test_summarise_two_numbers(self):
        phone = [{"Employee": "shivam (+91-8679040226)", "Total Calls": "150", "Connected Calls": "50",
                  "Conn. Calls Duration": "1h 20m 0s", "Working Hours": "4h 0m 0s", "Idle Hours": "2h 40m 0s"},
                 {"Employee": "Shivam(+91-6395923282)", "Total Calls": "60", "Connected Calls": "25",
                  "Conn. Calls Duration": "0h 52m 13s", "Working Hours": "2h 4m 6s", "Idle Hours": "1h 11m 53s"},
                 {"Employee": "Taran(+91-8679030226)", "Total Calls": "0", "Connected Calls": "0",
                  "Conn. Calls Duration": "", "Working Hours": "", "Idle Hours": ""}]
        wa = [{"Employee": "shivam (+91-8679040226)", "Connected Calls": "2", "Conn. Calls Duration": "0h 15m 0s"}]
        rows, contacts = cv.summarise("03/12/2026", phone, wa, {})
        self.assertEqual(len(rows), 1)
        s = rows[0]
        self.assertEqual((s["name"], s["calls"], s["connected"], s["talkSec"], s["workSec"]), ("Shivam", 210, 75, 7933, 21846))
        self.assertEqual(s["idleSec"], 13913)
        self.assertEqual((s["waCalls"], s["waTalkSec"]), (2, 900))
        self.assertEqual(len(contacts), 2)

    def test_focus_hours(self):
        focus = [{"Employee": "A (+91-1)", "Working Hours": "2h 30m 0s"},
                 {"Employee": "B (+91-2)", "Working Hours": "1h 30m 0s"}, {"Employee": "B (+91-3)", "Working Hours": "0h 59m 59s"}]
        rows, _ = cv.summarise("03/12/2026", [], [], {}, focus)
        got = {r["name"]: (r["focusSec"], r["focusMet"]) for r in rows}
        self.assertEqual(got, {"A": (9000, True), "B": (8999, False)})   # 2h 30m is the bar; two numbers add up

    def test_aliases(self):
        self.assertEqual(cv.person_key("Sourav Kumar", {"sourav kumar": "Sourav K"}), "Sourav K")


if __name__ == "__main__":
    unittest.main()


def test_whatsapp_number_from_wid():
    from whatsapp_sender import number_from_wid
    assert number_from_wid('"919876543210:12@c.us"') == "919876543210"
    assert number_from_wid("919876543210@c.us") == "919876543210"
    assert number_from_wid("") == ""
    assert number_from_wid("abc") == ""
