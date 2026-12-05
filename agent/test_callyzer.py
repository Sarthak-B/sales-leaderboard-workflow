import datetime as dt
import unittest

import callyzer_sync as cz


class Resp:
    def __init__(self, j, status=200, headers=None):
        self._j, self.status_code, self.headers = j, status, headers or {}

    def json(self):
        return self._j


def emp(name, num, calls, conn, dur, work):
    return {"emp_name": name, "emp_country_code": "91", "emp_number": num, "total_calls": calls,
            "total_connected_calls": conn, "total_duration": dur, "total_working_hours": work}


class T(unittest.TestCase):
    def test_seconds(self):
        self.assertEqual(cz.to_seconds("06:04:06"), 21846)
        self.assertEqual(cz.to_seconds(7933), 7933)
        self.assertEqual(cz.to_seconds("2h 12m 13s"), 7933)
        self.assertEqual(cz.to_seconds(None), 0)

    def test_person_key(self):
        self.assertEqual(cz.person_key("Sourav Kumar ", {}), "Sourav")
        self.assertEqual(cz.person_key("shivam", {}), "Shivam")
        self.assertEqual(cz.person_key("Shekhar (old)", {}), "Shekhar")
        self.assertEqual(cz.person_key("vivek Chauhan", {"vivek chauhan": "Vivek C"}), "Vivek C")

    def test_shivam_two_numbers_like_the_video(self):
        # Shivam has two numbers; HR ticks both. Talk time 2h 12m, working hours 6h 04m.
        phone = [emp("shivam", "8679040226", 150, 50, 5000, "04:00:00"),
                 emp("Shivam", "6395923282", 60, 25, 2933, "02:04:06"),
                 emp("Taran", "8679030226", 0, 0, 0, "00:00:00")]
        wa = [emp("Shivam", "8679040226", 3, 2, 900, "00:00:00")]
        rows, contacts = cz.summarise(dt.date(2026, 12, 3), phone, wa, {})
        self.assertEqual(len(rows), 1)          # Taran made no calls -> no row
        s = rows[0]
        self.assertEqual((s["name"], s["date"], s["calls"], s["connected"]), ("Shivam", "03/12/2026", 210, 75))
        self.assertEqual(s["talkSec"], 7933)
        self.assertEqual(s["workSec"], 21846)
        self.assertEqual(s["idleSec"], 21846 - 7933)
        self.assertEqual((s["waCalls"], s["waTalkSec"]), (2, 900))
        self.assertEqual(sorted(s["numbers"]), ["+916395923282", "+918679040226"])
        self.assertIn({"name": "Taran", "numbers": ["+918679030226"]}, contacts)

    def test_pages_and_rate_limit(self):
        calls, sleeps = [], []
        pages = [[emp(f"P{i}", str(i), 1, 1, 60, "00:01:00") for i in range(100)], [emp("Last", "1", 1, 1, 60, "00:01:00")]]

        def post(url, json, timeout, headers):
            calls.append(json)
            if len(calls) == 1:
                return Resp({}, 429, {"retry-after": "1"})
            return Resp({"result": {"employees": pages[json["page_no"] - 1]}})

        c = cz.Callyzer("t", post=post, sleep=sleeps.append)
        rows = c.employee_summary(dt.date(2026, 12, 3), "PhoneCall")
        self.assertEqual(len(rows), 101)
        self.assertEqual(calls[-1]["page_no"], 2)
        self.assertEqual(calls[0]["call_method"], "PhoneCall")
        frm, to = calls[0]["call_from"], calls[0]["call_to"]
        self.assertEqual(to - frm, 86399)
        self.assertEqual(dt.datetime.fromtimestamp(frm, cz.IST).strftime("%d/%m %H:%M"), "03/12 00:00")
        self.assertIn(1, sleeps)               # waited after the 429

    def test_result_as_list(self):
        c = cz.Callyzer("t", post=lambda *a, **k: Resp({"result": [emp("A", "1", 1, 1, 1, 0)]}), sleep=lambda s: None)
        self.assertEqual(len(c.employee_summary(dt.date(2026, 12, 3), "PhoneCall")), 1)

    def test_push_refused(self):
        with self.assertRaises(RuntimeError):
            cz.push("u", "t", [], [], post=lambda *a, **k: Resp({"ok": False, "error": "token"}))


if __name__ == "__main__":
    unittest.main()
