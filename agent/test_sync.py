import unittest
from sync_discipline import plan, match_row, to_hms, decide, col_letter, norm_date

HEADER = ["ID", "Submitted at", "Source", "Name", "Designation", "Date", "Reported (min)", "Phone (min)", "Meeting (min)",
          "Zoom (min)", "Personal (min)", "WhatsApp (min)", "Note", "Zoom links", "Screenshot IDs", "Original message",
          "Status", "WA verified (min)", "Accepted lines", "Accepted (min)", "Accepted (h:mm)", "Reviewed at", "Synced"]

def rep(name, date, status, acc, synced=""):
    r = [""] * len(HEADER)
    r[3], r[5], r[16], r[19], r[22] = name, date, status, str(acc), synced
    return r

TABS = {
    "FLEXI DISCIPLINE 01 Dec 26 to 15 Jan 27": [
        ["Date", "01/12/2026", "02/12/2026", "03/12/2026", "04/12/2026"],
        ["Asha", "05:30:00", "", "", ""],
        ["Rohan Verma", "", "", "05:27:00", ""],
        ["Rohit", "", "", "", ""],
    ],
    "Dec 26 - Jan 27 SORTED DATA": [["x"]],
}

class T(unittest.TestCase):
    def test_helpers(self):
        self.assertEqual(to_hms(327), "05:27:00")
        self.assertEqual(col_letter(0), "A"); self.assertEqual(col_letter(26), "AA")
        self.assertEqual(norm_date("'3/12/2026"), "03/12/2026")
        self.assertEqual(decide("", 10), "write"); self.assertEqual(decide("05:27:00", 327), "same"); self.assertEqual(decide("05:00:00", 327), "conflict")

    def test_names(self):
        names = ["Asha", "Rohan Verma", "Rohit"]
        self.assertEqual(match_row("asha k", names, {}), 0)          # unique first name
        self.assertEqual(match_row("Rohan", names, {}), 1)
        self.assertEqual(match_row("R. Verma", names, {"r. verma": "rohan verma"}), 1)
        self.assertIsNone(match_row("Nobody", names, {}))

    def test_plan(self):
        rows = [
            rep("Asha Kapoor", "'04/12/2026", "approved", 372),       # write D? -> E2
            rep("Rohan", "03/12/2026", "approved", 327),              # same
            rep("Rohan", "01/12/2026", "approved", 400),              # write B3
            rep("Asha", "01/12/2026", "approved", 300),               # conflict (05:30)
            rep("Rohit", "04/12/2026", "pending", 100),               # ignored
            rep("Rohit", "04/12/2026", "approved", 100, "synced x"),  # already synced -> ignored
            rep("Ghost", "04/12/2026", "approved", 100),              # name not found
            rep("Rohit", "20/01/2027", "approved", 100),              # no tab
        ]
        actions, marks = plan(rows, HEADER, TABS, {})
        self.assertEqual([(a["a1"], a["value"], a["report_row"]) for a in actions], [("E2", "06:12:00", 2), ("B3", "06:40:00", 4)])
        m = dict(marks)
        self.assertEqual(m[3], "already in sheet")
        self.assertTrue(m[5].startswith("conflict"))
        self.assertTrue(m[8].startswith("skipped: name"))
        self.assertTrue(m[9].startswith("skipped: no discipline tab"))
        self.assertNotIn(6, m); self.assertNotIn(7, m)

if __name__ == "__main__":
    unittest.main()
