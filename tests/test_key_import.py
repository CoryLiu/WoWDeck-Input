import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'voice'))
import keyfile
import minimax_asr


class KeyFile(unittest.TestCase):
    def write(self, folder, name, content):
        path = Path(folder)/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return path

    def test_reads_a_bare_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, 'minimax_key.txt', 'dummykey-abcdefghijklmnop\n')
            self.assertEqual(keyfile.read_key(path), 'dummykey-abcdefghijklmnop')

    def test_reads_an_assignment_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, 'minimax_key.txt', '# note\nMINIMAX_API_KEY="dummykey-abcdefghijklmnop"\n')
            self.assertEqual(keyfile.read_key(path), 'dummykey-abcdefghijklmnop')

    def test_skips_comments_and_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write(tmp, 'minimax_key.txt', '\n\n# comment\ndummykey-abcdefghijklmnop\n')
            self.assertEqual(keyfile.read_key(path), 'dummykey-abcdefghijklmnop')

    def test_finds_a_file_in_a_sub_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(tmp, 'Downloads/minimax_key.txt', 'dummykey-abcdefghijklmnop')
            self.assertEqual(keyfile.find_key((tmp,)), 'dummykey-abcdefghijklmnop')

    def test_ignores_other_file_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(tmp, 'notes.txt', 'dummykey-abcdefghijklmnop')
            self.assertEqual(keyfile.find_key((tmp,)), '')

    def test_missing_card_is_not_an_error(self):
        self.assertEqual(keyfile.find_key(('/nonexistent-media-root',)), '')


class ExtractKey(unittest.TestCase):
    def test_bare_key(self):
        self.assertEqual(minimax_asr.extract_key('dummykey-abcdefghijklmnop'), 'dummykey-abcdefghijklmnop')

    def test_strips_surrounding_whitespace(self):
        self.assertEqual(minimax_asr.extract_key('  dummykey-abcdefghijklmnop\n'), 'dummykey-abcdefghijklmnop')

    def test_key_inside_copied_page(self):
        text = 'API Key\ndummykey-abcdefghijklmnopqrstuvwxyz\n复制下面的内容'
        self.assertEqual(minimax_asr.extract_key(text), 'dummykey-abcdefghijklmnopqrstuvwxyz')

    def test_empty_is_rejected(self):
        with self.assertRaises(ValueError):
            minimax_asr.extract_key('   ')

    def test_plain_words_are_rejected(self):
        with self.assertRaises(ValueError):
            minimax_asr.extract_key('hello world')


if __name__ == '__main__':
    unittest.main()
