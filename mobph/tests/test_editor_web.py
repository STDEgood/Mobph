"""Web 编辑器后端测试（不启动 WebView，不依赖 pywebview）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mobph.editor import plugin as plugin_mod
from mobph.editor_web import api as api_mod
from mobph.editor_web.api import EditorApi


class TestEditorApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.project = self.base / 'project'
        self.project.mkdir()
        self.settings = self.base / 'editor-ui.json'
        self.patch_settings = mock.patch.object(
            api_mod, 'SETTINGS_PATH', self.settings)
        self.patch_settings.start()
        self.user_plugins = self.base / 'user-plugins'
        self.user_plugins.mkdir()
        self.patch_plugins = mock.patch.object(
            plugin_mod, 'USER_PLUGIN_DIR', self.user_plugins)
        self.patch_plugins.start()
        self.api = EditorApi()

    def tearDown(self):
        self.patch_plugins.stop()
        self.patch_settings.stop()
        self.tmp.cleanup()

    def test_language_data_comes_from_compiler(self):
        data = self.api._language_data()
        self.assertIn('column', data['widgets'])
        self.assertIn('padding', data['props'])
        self.assertIn('tapped', data['events'])
        self.assertIn('upper', data['builtins'])

    def test_file_operations(self):
        created = self.api.create_file(str(self.project), 'main.mob')
        self.assertTrue(created['ok'])
        path = created['path']
        written = self.api.write_file(
            path, 'android app "Demo"\n  title "Demo"\n')
        self.assertTrue(written['ok'])
        read = self.api.read_file(path)
        self.assertTrue(read['ok'])
        self.assertIn('android app "Demo"', read['content'])
        folder = self.api.create_folder(str(self.project), 'sub')
        self.assertTrue(folder['ok'])
        listing = self.api.list_dir(str(self.project))
        names = {e['name'] for e in listing['entries']}
        self.assertEqual(names, {'main.mob', 'sub'})
        renamed = self.api.rename_path(path, 'renamed.mob')
        self.assertTrue(renamed['ok'])
        self.assertTrue(Path(renamed['path']).is_file())
        removed = self.api.delete_path(renamed['path'])
        self.assertTrue(removed['ok'])
        self.assertFalse(Path(renamed['path']).exists())

    def test_settings_are_persisted(self):
        result = self.api.save_settings({'theme': 'dark', 'language': 'en'})
        self.assertTrue(result['ok'])
        raw = json.loads(self.settings.read_text(encoding='utf-8'))
        self.assertEqual(raw['theme'], 'dark')
        self.assertEqual(raw['language'], 'en')

    def test_plugin_commands_and_text_proxy(self):
        plugin_dir = self.project / '.mobph' / 'plugins'
        plugin_dir.mkdir(parents=True)
        plugin = plugin_dir / 'test_plugin.py'
        plugin.write_text(
            "KEYWORDS = ['mykw']\n"
            "SNIPPETS = {'hello': 'text \"hi\"'}\n"
            "def setup(api):\n"
            "    def cmd(editor):\n"
            "        text = editor.text.get('1.0', 'end-1c')\n"
            "        editor.text.insert('insert', '// top\\n')\n"
            "        editor.log('chars=%d' % len(text))\n"
            "    api.register_command('test command', cmd)\n",
            encoding='utf-8')
        result = self.api.set_project(str(self.project))
        self.assertTrue(result['ok'])
        payload = result['plugins']
        self.assertTrue(any(p['name'] == 'test_plugin' for p in payload['plugins']))
        self.assertIn('test command',
                      [c['name'] for c in payload['commands']])
        self.assertEqual(payload['snippets']['hello'], 'text "hi"')
        run = self.api.run_plugin_command(
            'test command', 'page Home\n', str(self.project / 'main.mob'))
        self.assertTrue(run['ok'], run.get('error'))
        self.assertEqual(run['text'], '// top\npage Home\n')
        self.assertEqual(run['logs'], ['chars=10'])
        self.assertEqual(run['cursor'], len('// top\n'))

    def test_completion(self):
        items = self.api.complete('page Home\n  column\n    ', 3, 4)
        self.assertIn('text', [name for name, _kind in items])


if __name__ == '__main__':
    unittest.main()
