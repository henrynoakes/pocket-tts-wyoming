import unittest

from pocket_tts_wyoming.text import Sentences, normalize


class TextTests(unittest.TestCase):
    def test_every_boundary(self):
        cases = {
            "Dr. Jones set it to -19.50 °C. Next!": [
                "Doctor Jones set it to minus nineteen point five zero degrees Celsius.",
                "Next!",
            ],
            "At 08:05 on 1944-06-06.": [
                "At eight oh five A M on the sixth of June nineteen forty four."
            ],
            "On 29/02/2024 at 4:00 p.m.": [
                "On the twenty ninth of February twenty twenty four at four P M"
            ],
            "It weighs 1,095.25 kg.": [
                "It weighs one thousand and ninety five point two five kilograms."
            ],
            "It was 1095, 1099, 1187, 1944 and 1940.": [
                "It was ten ninety five, ten ninety nine, eleven eighty seven, nineteen forty four and nineteen forty."
            ],
            "Wait! Then 3.5 km/h and 1 kg": [
                "Wait!",
                "Then three point five kilometres per hour and one kilogram",
            ],
            "See e.g. the U.K. forecast. Done.": ["See for example the U K forecast.", "Done."],
        }
        for text, expected in cases.items():
            for parts in [[text[:i], text[i:]] for i in range(len(text) + 1)] + [list(text)]:
                with self.subTest(parts=parts):
                    buffer = Sentences()
                    spans = [s for part in parts for s in buffer.feed(part)]
                    spans.extend(buffer.feed("", final=True))
                    self.assertEqual([normalize(s) for s in spans], expected)
                    self.assertEqual(buffer.feed("", final=True), [])

    def test_long_unpunctuated(self):
        buf = Sentences()
        prefix = "please check the lights upstairs " * 4
        spans = buf.feed(prefix + "on 1944-06-06 the temperature was 19.")
        self.assertTrue(spans)
        spans += buf.feed("5 °C", final=True)
        spoken = " ".join(normalize(s) for s in spans)
        self.assertEqual(spoken, normalize(prefix + "on 1944-06-06 the temperature was 19.5 °C"))

    def test_context(self):
        self.assertEqual(
            normalize("In 1944 we counted 1944 people."),
            "In nineteen forty four we counted one thousand nine hundred and forty four people.",
        )
        self.assertEqual(
            normalize("1095 W, 1°C, 25%, 003, 4 kWh"),
            "one thousand and ninety five watts, one degree Celsius, twenty five percent, zero zero three, four kilowatt hours",
        )
        self.assertEqual(normalize("2023-02-29 25:60"), "2023-02-29 25:60")
        self.assertEqual(normalize("Il est 12:00", "french"), "Il est 12:00")

    def test_early_commit_and_tail(self):
        buf = Sentences()
        self.assertEqual(buf.feed("Welcome home."), ["Welcome home."])
        self.assertEqual(buf.feed("It is 19."), [])
        self.assertEqual(buf.feed("9 today. Unfinished"), ["It is 19.9 today."])
        self.assertEqual(buf.feed("", final=True), ["Unfinished"])
        clause = "These are the important things that we wanted to explain about your home today,"
        self.assertEqual(buf.feed(clause + " and here are some details"), [clause])
