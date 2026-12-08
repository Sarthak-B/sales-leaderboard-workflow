import unittest

import callyzer_verify as cv


class T(unittest.TestCase):
    def test_secs(self):
        self.assertEqual(cv.secs("2h 12m 13s"), 7933)
        self.assertEqual(cv.secs("0h 0m 1s"), 1)
        self.assertEqual(cv.secs(""), 0)
        self.assertEqual(cv.secs("-"), 0)

    def test_split_employee(self):
        self.assertEqual(cv.split_employee("Ravi Kumar (+91-9000000110)"), ("Ravi Kumar", "+919000000110"))
        self.assertEqual(cv.split_employee("ravi(+91-9000000111)"), ("ravi", "+919000000111"))
        self.assertEqual(cv.split_employee("NoNumber"), ("NoNumber", ""))

    def test_summarise_two_numbers(self):
        phone = [{"Employee": "ravi (+91-9000000111)", "Total Calls": "150", "Connected Calls": "50",
                  "Conn. Calls Duration": "1h 20m 0s", "Working Hours": "4h 0m 0s", "Idle Hours": "2h 40m 0s"},
                 {"Employee": "Ravi(+91-9000000112)", "Total Calls": "60", "Connected Calls": "25",
                  "Conn. Calls Duration": "0h 52m 13s", "Working Hours": "2h 4m 6s", "Idle Hours": "1h 11m 53s"},
                 {"Employee": "Mina(+91-9000000113)", "Total Calls": "0", "Connected Calls": "0",
                  "Conn. Calls Duration": "", "Working Hours": "", "Idle Hours": ""}]
        wa = [{"Employee": "ravi (+91-9000000111)", "Connected Calls": "2", "Conn. Calls Duration": "0h 15m 0s"}]
        rows, contacts = cv.summarise("03/12/2026", phone, wa, {})
        self.assertEqual(len(rows), 1)
        s = rows[0]
        self.assertEqual((s["name"], s["calls"], s["connected"], s["talkSec"], s["workSec"]), ("Ravi", 210, 75, 7933, 21846))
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
        self.assertEqual(cv.person_key("Ravi Kumar", {"ravi kumar": "Ravi K"}), "Ravi K")


if __name__ == "__main__":
    unittest.main()


def test_whatsapp_number_from_wid():
    from whatsapp_sender import number_from_wid
    assert number_from_wid('"919876543210:12@c.us"') == "919876543210"
    assert number_from_wid("919876543210@c.us") == "919876543210"
    assert number_from_wid("") == ""
    assert number_from_wid("abc") == ""


def test_recordings_counted_per_person_across_numbers():
    from callyzer_verify import summarise
    phone = [{"Employee": "asha (+91-9000000001)", "Total Calls": "14", "Connected Calls": "7", "Conn. Calls Duration": "0h 27m 49s",
              "Working Hours": "0h 40m 23s", "Idle Hours": "7h 2m 52s"},
             {"Employee": "Asha- (+91-9000000002)", "Total Calls": "100", "Connected Calls": "27", "Conn. Calls Duration": "2h 49m 36s",
              "Working Hours": "4h 51m 27s", "Idle Hours": "18h 43m 53s"}]
    hist = ([{"emp": "asha (9000000001)", "to": "Unknown (+91-9111111111)", "at": "07 Dec 2026, 12:08 PM", "dur": "0h 0m 28s Not Found", "missing": True}] * 2 +
            [{"emp": "Asha- (9000000002)", "to": "x", "at": "07 Dec 2026, 1:00 PM", "dur": "0h 1m 2s", "missing": False}] * 5)
    rows, _ = summarise("07/12/2026", phone, [], {}, [], hist)
    s = rows[0]
    assert s["name"] == "Asha" and len(s["numbers"]) == 2
    assert s["workSec"] == 40 * 60 + 23 + 4 * 3600 + 51 * 60 + 27          # 5h 31m 50s, both numbers together
    assert s["recCalls"] == 7 and s["recMissing"] == 2
    assert s["recList"] == ["12:08 PM to +91-9111111111", "12:08 PM to +91-9111111111"]


def test_no_history_read_means_unknown_not_zero():
    from callyzer_verify import summarise
    rows, _ = summarise("07/12/2026", [{"Employee": "Ravi (+91-9000000003)", "Total Calls": "5", "Working Hours": "1h 0m 0s"}], [], {}, [])
    assert rows[0]["recCalls"] is None and rows[0]["recMissing"] is None
