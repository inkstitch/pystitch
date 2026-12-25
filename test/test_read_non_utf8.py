import io
import struct
import unittest

from pystitch import InfReader, TbfReader, ZhsReader
from pystitch.EmbConstant import COMMAND_MASK, STITCH
from pystitch.EmbPattern import EmbPattern
from pystitch.TbfWriter import write as write_tbf

NOT_UTF8 = "Вышивка".encode("cp1251")


def read(reader, data):
    pattern = EmbPattern()
    reader.read(io.BytesIO(data), pattern)
    return pattern


def stitch_count(pattern):
    return sum(1 for s in pattern.stitches if s[2] & COMMAND_MASK == STITCH)


class TestReadNonUtf8(unittest.TestCase):
    """Names in a local code page must not stop the rest of the file from loading. See #92."""

    def test_tbf_name(self):
        pattern = EmbPattern()
        pattern.add_block([(0, 0), (0, 100), (100, 100)], "red")
        pattern.metadata("name", "ABCDEFG")
        f = io.BytesIO()
        write_tbf(pattern.get_normalized_pattern(), f)
        good = f.getvalue()
        self.assertIn(b"ABCDEFG", good)
        self.assertEqual(read(TbfReader, good).get_metadata("name"), "ABCDEFG")

        result = read(TbfReader, good.replace(b"ABCDEFG", NOT_UTF8))
        self.assertIsNone(result.get_metadata("name"))
        self.assertGreater(stitch_count(result), 0)
        self.assertEqual(result.stitches, read(TbfReader, good).stitches)

    def test_inf_thread_names(self):
        def inf(description):
            body = b"\0\1\xff\0\0\0\1" + description + b"\0Chart\0"
            entry = struct.pack(">H", len(body) + 2) + body
            return struct.pack(">IIII", 1, 8, 0, 2) + entry * 2

        self.assertEqual(read(InfReader, inf(b"Red")).threadlist[0].description, "Red")

        threads = read(InfReader, inf(NOT_UTF8)).threadlist
        self.assertEqual([t.color & 0xFFFFFF for t in threads], [0xFF0000, 0xFF0000])
        self.assertEqual([t.description for t in threads], [None, None])
        self.assertEqual([t.chart for t in threads], ["Chart", "Chart"])

    def test_zhs_thread_names(self):
        def zhs(*names):
            text = b"".join(b"&$Chart&#" + name + b"&#1234\0\0" for name in names)
            header = bytes([len(names)]) + b"\xff\0\0" * len(names) + struct.pack("<H", len(text)) + text
            stitches = bytes([0x02, 0, 0] * 3 + [0x80, 0, 0])
            offsets = struct.pack("<II", 23 + len(header), 23)
            return b"\0" * 15 + offsets + header + stitches

        good = read(ZhsReader, zhs(b"Red", b"Green", b"Blue"))
        self.assertEqual([t.description for t in good.threadlist], ["Red", "Green", "Blue"])

        result = read(ZhsReader, zhs(b"Red", NOT_UTF8, b"Blue"))
        threads = result.threadlist
        self.assertEqual([t.color & 0xFFFFFF for t in threads], [0xFF0000] * 3)
        self.assertEqual([t.description for t in threads], ["Red", None, "Blue"])
        self.assertEqual([t.chart for t in threads], ["Chart"] * 3)
        self.assertEqual([t.catalog_number for t in threads], ["1234"] * 3)
        self.assertEqual(stitch_count(result), 3)
        self.assertEqual(result.stitches, good.stitches)
