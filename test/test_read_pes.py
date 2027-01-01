import io
import os
import struct
import unittest

import pystitch


def _pes_v8_string(value):
    return b"\xff\xfe\xff" + bytes([len(value)]) + value.encode("utf-16-le")


def _pes_v8_thread(catalog, rgb, description, brand):
    record = _pes_v8_string(catalog)
    record += bytes([(rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF])
    record += b"\x00"  # pad
    record += struct.pack("<I", 0x0A)  # custom color type
    record += _pes_v8_string(description)
    record += _pes_v8_string(brand)
    record += _pes_v8_string("")  # chart
    return record


def _make_pes_v8(threads, palette, metadata=(None, None, None, None, None)):
    header = bytearray()
    header += b"#PES0080"
    header += b"\x00\x00\x00\x00"  # pec block position placeholder
    header += b"\x00" * 4  # skip
    for value in metadata:
        header += _pes_v8_string(value) if value else b"\x00"
    header += b"\x00" * 38  # skip
    header += b"\x00"  # empty image_file string
    header += b"\x00" * 26  # skip
    header += struct.pack("<HHH", 0, 0, 0)  # fills, motifs, feather patterns
    header += struct.pack("<H", len(threads))
    for thread in threads:
        header += _pes_v8_thread(*thread)

    pec_offset = len(header)

    pec = bytearray()
    pec += b"LA:"  # label prefix
    pec += b"Unicorn".ljust(16, b" ")
    pec += b"\x00" * 0xF  # skip
    pec += b"\x00\x00"  # graphic stride, icon height
    pec += b"\x00" * 0xC  # skip
    color_changes = len(palette) - 1
    pec += bytes([color_changes])
    pec += bytes(palette)
    pec += b"\x00" * (0x1D0 - color_changes)  # seek to stitch block size
    stitches = b"\xff\x00"  # end stitch block
    after_value = pec_offset + len(pec) + 3
    stitch_end = after_value + 0x0B + len(stitches)
    stitch_end_value = stitch_end + 5 - after_value
    pec += stitch_end_value.to_bytes(3, "little")
    pec += b"\x00" * 0x0B
    pec += stitches

    data = header + pec
    data[8:12] = struct.pack("<I", pec_offset)
    return bytes(data)


class TestReadPes(unittest.TestCase):
    THREADS = [
        ("001", 0xF0F0F0, "29", "EMBROIDERY"),
        ("079", 0xFCBBC4, "27", "EMBROIDERY"),
        ("812", 0xFFF08D, "34", "EMBROIDERY"),
        ("027", 0xE3F35B, "61", "EMBROIDERY"),
        ("612", 0x915FAC, "9", "EMBROIDERY"),
        ("085", 0xF993BC, "43", "EMBROIDERY"),
        ("707", 0x293133, "23", "EMBROIDERY"),
    ]
    PALETTE = [0x1D, 0x1B, 0x22, 0x3D, 0x09, 0x2B, 0x17]

    def test_pes_v8_utf16_thread_records(self):
        data = _make_pes_v8(self.THREADS, self.PALETTE)
        pattern = pystitch.read_pes(io.BytesIO(data))

        self.assertEqual(len(pattern.threadlist), len(self.THREADS))
        for i, (catalog, rgb, description, brand) in enumerate(self.THREADS):
            thread = pattern.threadlist[i]
            self.assertEqual(thread.catalog_number, catalog)
            self.assertEqual(thread.color & 0xFFFFFF, rgb)
            self.assertEqual(thread.description, description)
            self.assertEqual(thread.brand, brand)

    def test_pes_v8_utf16_metadata(self):
        metadata = ("Unicorn", "Animals", "Author", "unicorn,embroidery", "Test comment")
        data = _make_pes_v8(self.THREADS, self.PALETTE, metadata)
        pattern = pystitch.read_pes(io.BytesIO(data))

        self.assertEqual(pattern.extras.get("name"), "Unicorn")
        self.assertEqual(pattern.extras.get("category"), "Animals")
        self.assertEqual(pattern.extras.get("author"), "Author")
        self.assertEqual(pattern.extras.get("keywords"), "unicorn,embroidery")
        self.assertEqual(pattern.extras.get("comments"), "Test comment")

    def test_pes_v8_plain_8bit_strings_still_work(self):
        header = bytearray()
        header += b"#PES0080"
        header += b"\x00\x00\x00\x00"
        header += b"\x00" * 4
        header += b"\x09PlainName"
        header += b"\x00" * 4  # remaining metadata strings
        header += b"\x00" * 38
        header += b"\x00"
        header += b"\x00" * 26
        header += struct.pack("<HHH", 0, 0, 0)
        header += struct.pack("<H", 1)
        header += b"\x03" + b"001"
        header += bytes([0xF0, 0xF0, 0xF0])
        header += b"\x00"
        header += struct.pack("<I", 0x0A)
        header += b"\x02" + b"29"
        header += b"\x0a" + b"EMBROIDERY"
        header += b"\x00"  # chart

        pec_offset = len(header)
        pec = bytearray()
        pec += b"LA:" + b"Unicorn".ljust(16, b" ")
        pec += b"\x00" * 0xF
        pec += b"\x00\x00"
        pec += b"\x00" * 0xC
        pec += b"\x00"  # zero color changes
        pec += bytes([0x1D])
        pec += b"\x00" * 0x1D0
        stitches = b"\xff\x00"
        after_value = pec_offset + len(pec) + 3
        stitch_end = after_value + 0x0B + len(stitches)
        pec += (stitch_end + 5 - after_value).to_bytes(3, "little")
        pec += b"\x00" * 0x0B
        pec += stitches

        data = header + pec
        data[8:12] = struct.pack("<I", pec_offset)
        pattern = pystitch.read_pes(io.BytesIO(bytes(data)))

        self.assertEqual(pattern.extras.get("name"), "PlainName")
        self.assertEqual(len(pattern.threadlist), 1)
        thread = pattern.threadlist[0]
        self.assertEqual(thread.catalog_number, "001")
        self.assertEqual(thread.color & 0xFFFFFF, 0xF0F0F0)
        self.assertEqual(thread.description, "29")
        self.assertEqual(thread.brand, "EMBROIDERY")

    def test_pes_v8_real_file(self):
        path = os.path.join(
            os.path.dirname(__file__), "Unicorn_Embroidery_2026_6.pes"
        )
        pattern = pystitch.read_pes(path)

        self.assertEqual(pattern.extras.get("version"), 8)
        self.assertEqual(pattern.extras.get("Name"), "Unicorn")
        self.assertEqual(len(pattern.threadlist), len(self.THREADS))
        for i, (catalog, rgb, description, brand) in enumerate(self.THREADS):
            thread = pattern.threadlist[i]
            self.assertEqual(thread.catalog_number, catalog)
            self.assertEqual(thread.color & 0xFFFFFF, rgb)
            self.assertEqual(thread.description, description)
            self.assertEqual(thread.brand, brand)


if __name__ == "__main__":
    unittest.main()
