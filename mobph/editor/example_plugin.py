"""示例插件：统计与片段。

放在 `~/.mobph/plugins/` 或 `<项目>/.mobph/plugins/` 下即被自动加载。
"""

KEYWORDS = ['我的关键字']

SNIPPETS = {
    '网络请求（GET + 异常）': '''try
  set raw = await get "https://example.com/api"
  set value = json_get(raw, "key")
catch err
  toast "请求失败：" + err
''',
    '列表页骨架': '''page ListPage
  column fill #F2F2F7 padding 16
    set items = []

    for item in items
      card fill #FFFFFF radius 8 padding 10 margin 4
        text "{item}"
''',
}


def setup(api):
    api.register_command('统计：行数 / 字符数', show_stats)
    api.register_command('生成页面骨架', insert_page_boilerplate)
    api.add_completions(['json_get', 'save_json', 'load_list'])


def show_stats(editor):
    text = editor.text.get('1.0', 'end-1c')
    lines = text.count('\n') + 1
    pages = sum(1 for ln in text.splitlines() if ln.strip().startswith('page '))
    editor.log(f'[统计] 行数 {lines}，字符数 {len(text)}，页面数 {pages}')
    from tkinter import messagebox
    messagebox.showinfo('统计', f'行数：{lines}\n字符数：{len(text)}\n'
                             f'页面数：{pages}')


def insert_page_boilerplate(editor):
    name = 'NewPage'
    text = (f'\n\npage {name}\n  column fill #F2F2F7 padding 16\n'
            f'    text "新页面" size 24 bold color #111\n')
    editor.text.insert('insert', text)
    editor.apply_highlight()
    editor.log(f'[插件] 已插入页面骨架 {name}')
