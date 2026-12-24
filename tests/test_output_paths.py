import os
import tempfile
import unittest
from unittest.mock import patch

import main


class OutputPathTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.output_dir_patch = patch.object(main.config, "OUTPUT_DIR", self.temp_dir.name)
        self.output_dir_patch.start()

    def tearDown(self):
        self.output_dir_patch.stop()
        self.temp_dir.cleanup()

    def test_single_video_path_has_no_playlist_prefix(self):
        expected = os.path.join(self.temp_dir.name, "Introduction.md")
        self.assertEqual(main.get_output_path("Introduction"), expected)

    def test_playlist_path_includes_index(self):
        expected = os.path.join(self.temp_dir.name, "03 - Introduction.md")
        self.assertEqual(main.get_output_path("Introduction", 3), expected)

    def test_note_exists_matches_playlist_save_path(self):
        main.save_notes("# Notes", "Introduction", 3)
        self.assertTrue(main.note_exists("Introduction", 3))
        self.assertFalse(main.note_exists("Introduction"))

    def test_note_exists_matches_single_video_save_path(self):
        main.save_notes("# Notes", "Introduction")
        self.assertTrue(main.note_exists("Introduction"))

    def test_filename_is_sanitized(self):
        path = main.get_output_path("../Lecture: 1", 2)
        self.assertEqual(os.path.basename(path), "02 - ..-Lecture- 1.md")

    def test_accepts_official_notebooklm_host(self):
        self.assertTrue(
            main.is_notebooklm_url("https://notebooklm.google.com/notebook/abc123")
        )

    def test_rejects_lookalike_notebooklm_hosts(self):
        self.assertFalse(main.is_notebooklm_url("https://notebooklm.google.com.evil.test/notebook/abc"))
        self.assertFalse(main.is_notebooklm_url("https://evil.test/notebooklm.google.com"))
        self.assertFalse(main.is_notebooklm_url("https://google.com"))


if __name__ == "__main__":
    unittest.main()
