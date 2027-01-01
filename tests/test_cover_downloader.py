import struct
import tempfile
import unittest
from pathlib import Path

from steam_python_tools.cover_downloader import (
    find_local_cover,
    image_info,
    resolve_grid_dir,
)


def png_header(width: int, height: int) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + struct.pack(">II", width, height) + b"\x08\x06\x00\x00\x00"


def jpeg_header(width: int, height: int) -> bytes:
    # SOI + APP0 (len 4) + SOF0 (len 11, precision 8, height, width, 1 component)
    return b"\xff\xd8\xff\xe0\x00\x04\x00\x00\xff\xc0\x00\x0b\x08" + struct.pack(">HH", height, width) + b"\x01\x01\x11\x00"


def webp_vp8l_header(width: int, height: int) -> bytes:
    w, h = width - 1, height - 1
    bits = w | (h << 14)
    payload = b"\x2f" + bits.to_bytes(4, "little") + b"\x00\x00\x00"
    chunk = b"VP8L" + len(payload).to_bytes(4, "little") + payload
    riff_size = 4 + len(chunk)
    return b"RIFF" + riff_size.to_bytes(4, "little") + b"WEBP" + chunk


class CoverDownloaderTests(unittest.TestCase):
    def test_image_info_png_jpeg_webp(self):
        self.assertEqual(image_info(png_header(600, 900)), (600, 900, ".png"))
        self.assertEqual(image_info(jpeg_header(600, 900)), (600, 900, ".jpg"))
        self.assertEqual(image_info(webp_vp8l_header(600, 900)), (600, 900, ".webp"))
        with self.assertRaises(ValueError):
            image_info(b"not an image")

    def test_resolve_grid_dir_and_local_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            steam = Path(tmp) / "Steam"
            (steam / "userdata" / "12345678" / "config").mkdir(parents=True)
            grid = resolve_grid_dir(str(steam))
            self.assertEqual(grid, steam / "userdata" / "12345678" / "config" / "grid")

            custom = Path(tmp) / "custom-grid"
            custom.mkdir()
            (custom / "440p.webp").write_bytes(b"x")
            self.assertEqual(find_local_cover(custom, "440"), custom / "440p.webp")
            self.assertIsNone(find_local_cover(custom, "730"))

    def test_resolve_grid_dir_requires_user_when_multiple_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            steam = Path(tmp)
            (steam / "userdata" / "111").mkdir(parents=True)
            (steam / "userdata" / "222").mkdir(parents=True)
            with self.assertRaises(ValueError):
                resolve_grid_dir(str(steam))
            self.assertEqual(
                resolve_grid_dir(str(steam), user_id="222"),
                steam / "userdata" / "222" / "config" / "grid",
            )


if __name__ == "__main__":
    unittest.main()
