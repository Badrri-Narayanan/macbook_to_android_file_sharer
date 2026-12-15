import hashlib
import unittest
import xml.etree.ElementTree as ET

from macbridge import qr

FINDER = ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"]


def rows(matrix):
    return ["".join("1" if cell else "0" for cell in row) for row in matrix]


class QrMatrixTest(unittest.TestCase):
    def test_matches_code_verified_with_a_real_scanner(self):
        # This exact matrix was decoded by macOS's QR reader when the encoder was written.
        matrix = qr.qr_matrix("http://192.168.1.3:8765/?t=AbCdEfGh_jKlMn-p")
        digest = hashlib.sha256("".join(rows(matrix)).encode()).hexdigest()
        self.assertEqual(digest, "aabada59e1b6bb111d66b4979826854df417e7f21c1a2de662fc4857b0b03675")

    def test_size_grows_with_content(self):
        for length, size in ((1, 21), (17, 21), (18, 25), (32, 25), (33, 29), (53, 29), (54, 33), (78, 33), (79, 37), (106, 37)):
            matrix = qr.qr_matrix("x" * length)
            self.assertEqual((len(matrix), len(matrix[0])), (size, size), "length %d" % length)

    def test_rejects_text_that_does_not_fit(self):
        with self.assertRaises(ValueError):
            qr.qr_matrix("x" * 107)

    def test_counts_bytes_not_characters(self):
        self.assertEqual(len(qr.qr_matrix("é" * 9)), 25)  # 18 bytes no longer fit version 1

    def test_has_finder_patterns_in_three_corners(self):
        matrix = rows(qr.qr_matrix("hello"))
        size = len(matrix)
        for top, left in ((0, 0), (0, size - 7), (size - 7, 0)):
            self.assertEqual([row[left:left + 7] for row in matrix[top:top + 7]], FINDER)

    def test_has_timing_patterns_and_dark_module(self):
        matrix = qr.qr_matrix("hello")
        size = len(matrix)
        for i in range(8, size - 8):
            self.assertEqual(matrix[6][i], i % 2 == 0)
            self.assertEqual(matrix[i][6], i % 2 == 0)
        self.assertTrue(matrix[size - 8][8])

    def test_both_format_copies_say_level_l_mask_0(self):
        matrix = qr.qr_matrix("hello")
        size = len(matrix)
        expected = [(0b111011111000100 >> i) & 1 for i in range(15)]
        first = [matrix[i][8] for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [matrix[8][c] for c in (7, 5, 4, 3, 2, 1, 0)]
        second = [matrix[8][size - 1 - i] for i in range(8)] + [matrix[size - 15 + i][8] for i in range(8, 15)]
        self.assertEqual([int(v) for v in first], expected)
        self.assertEqual([int(v) for v in second], expected)


class ReedSolomonTest(unittest.TestCase):
    def test_codeword_has_zero_syndromes(self):
        # A valid Reed-Solomon codeword evaluates to zero at each of the first n powers of alpha.
        def multiply(a, b):
            result = 0
            while b:
                if b & 1:
                    result ^= a
                a <<= 1
                if a & 0x100:
                    a ^= 0x11D
                b >>= 1
            return result

        data = list(range(1, 56))
        codeword = data + qr._rs_remainder(data, 15)
        alpha_power = 1
        for _ in range(15):
            value = 0
            for byte in codeword:
                value = multiply(value, alpha_power) ^ byte
            self.assertEqual(value, 0)
            alpha_power = multiply(alpha_power, 2)


class QrSvgTest(unittest.TestCase):
    def test_draws_one_square_per_dark_module_inside_a_quiet_zone(self):
        text = "http://192.168.1.50:8765/?t=abc"
        matrix = qr.qr_matrix(text)
        svg = ET.fromstring(qr.qr_svg(text, quiet=4))
        side = len(matrix) + 8
        self.assertEqual(svg.get("viewBox"), "0 0 %d %d" % (side, side))
        path = svg.find("{http://www.w3.org/2000/svg}path").get("d")
        self.assertEqual(path.count("M"), sum(map(sum, matrix)))
        self.assertTrue(path.startswith("M4 4h1v1h-1z"))  # top-left finder corner, after the quiet zone


if __name__ == "__main__":
    unittest.main()
