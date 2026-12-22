"""The published tree must not name commercial EDA products (see tools/check_public_release.py)."""

import unittest

from tools.check_public_release import find_names, scan_tree


class TestVendorNeutrality(unittest.TestCase):
    def test_published_tree_is_clean(self) -> None:
        self.assertEqual(scan_tree(), [])

    def test_scanner_sees_names_inside_identifiers(self) -> None:
        # Assembled at runtime so this file stays clean itself.
        name = "".join(["h", "f", "s", "s"])
        for text in (name, name.upper(), f"run_{name}_job", f"{name.capitalize()}Adapter", f"{name}2026"):
            self.assertEqual(len(find_names(text)) > 0, True, text)
        self.assertEqual(find_names("openEMS and KiCad obey Maxwell's equations"), [])


if __name__ == "__main__":
    unittest.main()
