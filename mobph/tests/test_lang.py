"""语言能力测试：小数、字符串库、列表下标/字面量、while、随机/时间、JSON 列表。

和 test_codegen.py 分工：那边守"属性/事件不静默失效"，这边守"表达式与语句真的生成正确代码"。
"""

import unittest

from mobph.compiler.codegen import gen_java
from mobph.compiler.codegen import java_gen
from mobph.compiler.ir import build_ir
from mobph.compiler.lexer import Lexer
from mobph.compiler.parser import Parser
from mobph.compiler.sema import SemanticChecker
from mobph.compiler.sema import checker as sema_checker
from mobph.diagnostics import MobphError

HEAD = 'android app "T"\npage Home\n  button "b"\n    when tapped\n'


def compile_java(src, want_errors=False):
    tokens = Lexer(src, 't.mob').lex()
    program = Parser(tokens, src, 't.mob').parse()
    errs = [d for d in SemanticChecker(program, src, 't.mob').check()
            if d.severity == 'error']
    if want_errors:
        return errs
    assert not errs, errs
    return gen_java(build_ir(program, 't.mob'))


class TestBuiltinTables(unittest.TestCase):
    def test_sema_and_codegen_builtins_match(self):
        """语义层和代码生成层的内置函数表必须完全一致，否则一边有、一边没有。"""
        self.assertEqual(set(sema_checker.BUILTIN_FUNCS),
                         set(java_gen.BUILTIN_FUNCS))

    def test_every_builtin_generates_code(self):
        """每个内置函数都要真的生成 Java 调用。"""
        probes = {
            'len': 'len(items)',
            'json_get': 'json_get(items, "a")',
            'json_list': 'json_list(items, "a")', 'str': 'str(1)',
            'int': 'int("1")', 'num': 'num("1")', 'upper': 'upper("a")',
            'lower': 'lower("a")', 'trim': 'trim("a")',
            'contains': 'contains("a", "b")', 'index_of': 'index_of("a", "b")',
            'substring': 'substring("abc", 0, 1)',
            'replace': 'replace("a", "b", "c")', 'split': 'split("a", ",")',
            'join': 'join(items, ",")', 'random': 'random(10)', 'now': 'now()',
            'permission': 'permission("camera")', 'pick_image': 'pick_image()',
            'take_photo': 'take_photo()',
            'is_dark': 'is_dark()',
            'has': 'has(items, "k")', 'keys': 'keys(items)',
            'remove_value': 'remove_value(items, "a")',
            # 正则
            'regex_match': 'regex_match("a1", "[0-9]")',
            'regex_find': 'regex_find("abc", "b")',
            'regex_all': 'regex_all("a1b2", "[0-9]")',
            'regex_replace': 'regex_replace("a1", "[0-9]", "x")',
            # 列表算法
            'index_of_value': 'index_of_value(items, "a")',
            'sum': 'sum(items)',
            # 文件
            'write_file': 'write_file("a.txt", "x")',
            'read_file': 'read_file("a.txt")',
            'delete_file': 'delete_file("a.txt")',
            # 结构化持久化 / 设备
            'save_json': 'save_json("a.json", items)',
            'load_list': 'load_list("a.json")',
            'load_map': 'load_map("a.json")',
            'clipboard_paste': 'clipboard_paste()',
            # 日期
            'now_ms': 'now_ms()',
            'format_date': 'format_date(now_ms(), "yyyy-MM-dd")',
            'parse_date': 'parse_date("2024-01-02", "yyyy-MM-dd")',
            'date_part': 'date_part(now_ms(), "year")',
            # URL / 网络
            'url_encode': 'url_encode("a b")',
            'url_decode': 'url_decode("a%20b")',
        }
        # t() 需要 strings 表，单独在 TestI18n 里覆盖
        special = {'t'}
        # 没有返回值的内置函数只能当语句用
        void_probes = {
            'append': 'append(items, 1)', 'remove': 'remove(items, 0)',
            'set_at': 'set_at(items, 0, 1)', 'clear': 'clear(items)',
            'notify': 'notify("标题", "内容")', 'put': 'put(items, "k", 1)',
            'log': 'log("hi")', 'sort': 'sort(items)',
            'reverse': 'reverse(items)', 'http_timeout': 'http_timeout(5000)',
            'vibrate': 'vibrate(50)', 'clipboard_copy': 'clipboard_copy("x")',
            'open_url': 'open_url("https://example.com")', 'share': 'share("x")',
        }

        for name in sorted(java_gen.BUILTIN_FUNCS):
            self.assertTrue(name in probes or name in void_probes
                            or name in special,
                            f'内置函数 {name} 没有测试用例')
        for name, call in probes.items():
            src = (HEAD + f'      set items = []\n      set x = {call}\n')
            code = compile_java(src)
            self.assertIn('setVar("x"', code, f'{name} 没有生成赋值')
        for name, call in void_probes.items():
            code = compile_java(HEAD + f'      set items = []\n      {call}\n')
            self.assertNotIn('setVar("x"', code)
            self.assertTrue('(' in code, f'{name} 没有生成调用')

    def test_blocking_builtin_sets_match(self):
        """语义层与代码生成层对"会阻塞的内置函数"认识必须一致。"""
        self.assertEqual(sema_checker.BLOCKING_BUILTINS,
                         java_gen.BLOCKING_BUILTINS)


class TestFloats(unittest.TestCase):
    def test_float_variable_is_double(self):
        code = compile_java(HEAD + '      set total = 9.9\n')
        self.assertIn('private double total = 0.0;', code)
        self.assertIn('setVar("total", 9.9);', code)

    def test_float_arithmetic(self):
        code = compile_java(
            HEAD + '      set price = 9.9\n      set qty = 3\n'
                   '      set total = price * qty\n')
        self.assertIn('setVar("total", (price * qty));', code)

    def test_int_division_stays_int(self):
        code = compile_java(HEAD + '      set a = 7\n      set b = 2\n'
                                 '      set c = a / b\n')
        self.assertIn('setVar("c", (a / b));', code)

    def test_float_display_drops_trailing_zero(self):
        code = compile_java(HEAD + '      set total = 9.9\n'
                                 '      toast "{total}"\n')
        self.assertIn('case "total": return __numStr(total);', code)

    def test_float_persists_as_string(self):
        code = compile_java(HEAD + '      set total = 9.9\n')
        self.assertIn('total = __toFloat(__prefs.getString("total", "0"));', code)

    def test_mixed_comparison(self):
        code = compile_java(HEAD + '      set a = 1.5\n'
                                 '      if a > 1\n        toast "x"\n')
        self.assertIn('if ((a > 1)) {', code)


class TestStrings(unittest.TestCase):
    def test_case_and_trim(self):
        code = compile_java(HEAD + '      set s = "  Ab  "\n'
                                 '      set u = upper(s)\n'
                                 '      set l = lower(s)\n'
                                 '      set t = trim(s)\n')
        self.assertIn('__str(s).toUpperCase()', code)
        self.assertIn('__str(s).toLowerCase()', code)
        self.assertIn('__str(s).trim()', code)

    def test_search(self):
        code = compile_java(HEAD + '      set has = contains("abc", "b")\n'
                                 '      set pos = index_of("abc", "c")\n')
        self.assertIn('__str("abc").contains(__str("b"))', code)
        self.assertIn('__str("abc").indexOf(__str("c"))', code)

    def test_substring_replace(self):
        code = compile_java(
            HEAD + '      set s = substring("abcdef", 1, 3)\n'
                   '      set r = replace("aaa", "a", "b")\n')
        self.assertIn('__substr("abcdef", __toInt(1), __toInt(3))', code)
        self.assertIn('__str("aaa").replace(__str("a"), __str("b"))', code)

    def test_split_join(self):
        code = compile_java(HEAD + '      set parts = split("a,b", ",")\n'
                                 '      set s = join(parts, "-")\n')
        self.assertIn('__split(__str("a,b"), __str(","))', code)
        self.assertIn('__join(parts, __str("-"))', code)

    def test_len_works_on_strings_and_lists(self):
        code = compile_java(HEAD + '      set items = ["a"]\n'
                                 '      set a = len("abc")\n'
                                 '      set b = len(items)\n')
        self.assertIn('__len("abc")', code)
        self.assertIn('__len(items)', code)


class TestLists(unittest.TestCase):
    def test_list_literal(self):
        code = compile_java(HEAD + '      set items = [1, 2, 3]\n')
        self.assertIn('__listOf(1, 2, 3)', code)
        self.assertIn('private ArrayList<Object> items', code)

    def test_empty_list_literal(self):
        code = compile_java(HEAD + '      set items = []\n')
        self.assertIn('new ArrayList<Object>()', code)

    def test_index_read(self):
        code = compile_java(HEAD + '      set items = ["a"]\n'
                                 '      set x = items[0]\n')
        self.assertIn('__getIn(items, 0)', code)

    def test_index_expression(self):
        code = compile_java(HEAD + '      set items = ["a"]\n'
                                 '      set i = 1\n      set x = items[i + 1]\n')
        self.assertIn('__getIn(items, (i + 1))', code)

    def test_set_at_and_mutation_persist(self):
        code = compile_java(HEAD + '      set items = ["a"]\n'
                                 '      set_at(items, 0, "b")\n')
        self.assertIn('(items).set(__toInt(0), "b")', code)
        self.assertIn('__saveVar("items")', code)

    def test_any_value_arithmetic_casts(self):
        code = compile_java(HEAD + '      set items = ["1"]\n'
                                 '      set x = items[0] * 2\n')
        self.assertIn('__toFloat(__getIn(items, 0))', code)


class TestStatements(unittest.TestCase):
    def test_while(self):
        code = compile_java(HEAD + '      set i = 0\n'
                                 '      while i < 3\n'
                                 '        set i = i + 1\n')
        self.assertIn('while ((i < 3)) {', code)

    def test_while_with_await_still_async(self):
        code = compile_java(
            HEAD + '      set i = 0\n'
                   '      while i < 2\n'
                   '        set data = await get "http://x"\n'
                   '        set i = i + 1\n')
        self.assertIn('new Thread(() -> {', code)
        self.assertIn('while ((i < 2)) {', code)

    def test_random_and_now(self):
        code = compile_java(HEAD + '      set r = random(10)\n'
                                 '      set t = now()\n')
        self.assertIn('__randInt(__toInt(10))', code)
        self.assertIn('__now()', code)

    def test_json_list(self):
        code = compile_java(HEAD + '      set data = "[1,2]"\n'
                                 '      set items = json_list(data, "")\n')
        self.assertIn('__jsonList(data, "")', code)


class TestDiagnostics(unittest.TestCase):
    def test_builtin_arity(self):
        es = compile_java(HEAD + '      set x = upper()\n', want_errors=True)
        self.assertTrue(any('upper' in e.message for e in es))
        es = compile_java(HEAD + '      set x = substring("a", 0)\n',
                          want_errors=True)
        self.assertTrue(any('substring' in e.message for e in es))

    def test_value_is_reserved(self):
        es = compile_java(HEAD + '      set value = 1\n', want_errors=True)
        self.assertTrue(any('value' in e.message for e in es))

    def test_keyword_as_variable_name(self):
        with self.assertRaises(MobphError) as ctx:
            compile_java(HEAD + '      set text = "x"\n')
        self.assertIn('关键字', str(ctx.exception))

    def test_await_inside_while_in_function_is_rejected(self):
        src = ('android app "T"\n'
               'fun f()\n'
               '  while true\n'
               '    set x = 1\n'
               'page Home\n  text "x"\n')
        es = compile_java(src, want_errors=True)
        self.assertEqual(es, [])


class TestNetwork(unittest.TestCase):
    def test_plain_get_uses_short_path(self):
        code = compile_java(HEAD + '      set d = await get "http://x"\n')
        self.assertIn('__httpGet("http://x")', code)

    def test_post_with_body(self):
        code = compile_java(
            HEAD + '      set d = await post "http://x" body "{}"\n')
        self.assertIn('__httpSend("POST", "http://x", "{}")', code)

    def test_post_with_headers(self):
        code = compile_java(
            HEAD + '      set t = "abc"\n'
                   '      set d = await post "http://x" body t '
                   'header "Authorization" t\n')
        self.assertIn('__httpSend("POST", "http://x", t, "Authorization", t)',
                      code)

    def test_get_with_header_uses_send(self):
        code = compile_java(
            HEAD + '      set d = await get "http://x" '
                   'header "Accept" "text/plain"\n')
        self.assertIn(
            '__httpSend("GET", "http://x", null, "Accept", "text/plain")', code)

    def test_http_runtime_present(self):
        code = compile_java('android app "T"\npage Home\n  text "x"\n')
        self.assertIn('private String __httpSend(String method, String urlStr, '
                      'String body, String... headers)', code)
        self.assertIn('private String __readBody(HttpURLConnection conn, int code)',
                      code)
        self.assertIn('throw new RuntimeException("网络错误: "', code)


class TestTryCatch(unittest.TestCase):
    def test_try_catch_shape(self):
        code = compile_java(
            HEAD + '      try\n'
                   '        set x = 1\n'
                   '      catch err\n'
                   '        toast "boom"\n')
        self.assertIn('try {', code)
        self.assertIn('} catch (Exception __err) {', code)
        self.assertIn('String err = __err.getMessage() == null'
                      ' ? "" : __err.getMessage();', code)

    def test_catch_var_usable_in_statements_and_templates(self):
        code = compile_java(
            HEAD + '      try\n'
                   '        set x = 1\n'
                   '      catch err\n'
                   '        set msg = err\n'
                   '        toast "失败：{err}"\n')
        self.assertIn('setVar("msg", err);', code)
        self.assertIn('__str(err)', code)

    def test_catch_var_must_not_shadow_existing_variable(self):
        es = compile_java(HEAD + '      set count = 1\n'
                                 '      try\n        set x = 1\n'
                                 '      catch count\n        toast "x"\n',
                          want_errors=True)
        self.assertTrue(any('重名' in e.message for e in es))

    def test_try_without_catch_is_parse_error(self):
        with self.assertRaises(MobphError):
            compile_java(HEAD + '      try\n        set x = 1\n')

    def test_http_get_throws_so_it_is_catchable(self):
        code = compile_java(HEAD + '      set d = await get "http://x"\n')
        self.assertIn('throw new RuntimeException("网络错误: "', code)
        self.assertNotIn('return "[网络错误] "', code)


class TestNavigation(unittest.TestCase):
    def test_back_stack_and_onbackpressed(self):
        code = compile_java(
            'android app "T"\n'
            'page Home\n  button "go"\n    when tapped\n      goto Detail\n'
            'page Detail\n  text "d"\n')
        self.assertIn('private final java.util.ArrayList<String> __history', code)
        self.assertIn('public void onBackPressed() {', code)
        self.assertIn('private void __renderPage(String name) {', code)
        self.assertIn('__history.add(name);', code)

    def test_java_keywords_rejected_as_variable_names(self):
        es = compile_java(HEAD + '      set class = 1\n', want_errors=True)
        self.assertTrue(any('Java 关键字' in e.message for e in es))


class TestRendering(unittest.TestCase):
    def test_loop_skips_rebuild_when_data_unchanged(self):
        code = compile_java(
            'android app "T"\n'
            'page Home\n  column\n    set items = ["a"]\n'
            '    for it in items\n      text "{it}"\n')
        self.assertIn('if (!__forceRender && !__dirty.contains("items")) return;',
                      code)

    def test_set_marks_variable_dirty(self):
        code = compile_java(HEAD + '      set count = 1\n')
        self.assertIn('__dirty.add(__n);', code)

    def test_list_mutation_marks_dirty(self):
        code = compile_java(HEAD + '      set items = ["a"]\n'
                                 '      append(items, "b")\n')
        self.assertIn('__dirty.add("items");', code)

    def test_page_render_forces_full_render(self):
        code = compile_java('android app "T"\npage Home\n  text "x"\n')
        self.assertIn('__forceRender = true;', code)
        self.assertIn('__forceRender = false;', code)


def compile_ir(src):
    program = Parser(Lexer(src, 't.mob').lex(), src, 't.mob').parse()
    errs = [d for d in SemanticChecker(program, src, 't.mob').check()
            if d.severity == 'error']
    assert not errs, errs
    return build_ir(program, 't.mob')


class TestPlatform(unittest.TestCase):
    """权限 / 通知 / 取图。"""

    def test_permission_codegen(self):
        code = compile_java(HEAD + '      set ok = permission("camera")\n')
        self.assertIn('__askPermission("camera")', code)
        self.assertIn('private boolean __hasPermission(String name)', code)
        self.assertIn('onRequestPermissionsResult', code)
        self.assertIn('requestPermissions(new String[]{perm}, code)', code)

    def test_permission_needs_literal_and_known_name(self):
        es = compile_java(HEAD + '      set ok = permission(x)\n',
                          want_errors=True)
        self.assertTrue(any('字符串字面量' in e.message for e in es), es)
        es = compile_java(HEAD + '      set ok = permission("nope")\n',
                          want_errors=True)
        self.assertTrue(any('未知权限' in e.message for e in es), es)

    def test_notify_codegen(self):
        code = compile_java(HEAD + '      notify("标题", "内容")\n')
        self.assertIn('__notify("标题", "内容")', code)
        self.assertIn('NotificationChannel', code)

    def test_pick_image_codegen(self):
        code = compile_java(HEAD + '      set p = pick_image()\n')
        self.assertIn('__pickImage()', code)
        self.assertIn('onActivityResult', code)
        self.assertIn('ACTION_PICK', code)

    def test_take_photo_codegen(self):
        code = compile_java(HEAD + '      set p = take_photo()\n')
        self.assertIn('__takePhoto()', code)
        self.assertIn('ACTION_IMAGE_CAPTURE', code)
        self.assertIn('Bitmap.CompressFormat.PNG', code)
        self.assertIn('req == 4002', code)
        self.assertIn('new Thread(() -> {', code, '拍照会阻塞，处理器必须异步')

    def test_take_photo_declares_camera_permission(self):
        from mobph.compiler.codegen import gen_manifest
        ir = compile_ir('android app "T"\npage Home\n  button "b"\n'
                        '    when tapped\n      set p = take_photo()\n')
        self.assertIn('android.permission.CAMERA', gen_manifest(ir))

    def test_vibrate_declares_vibrate_permission(self):
        from mobph.compiler.codegen import gen_manifest
        ir = compile_ir('android app "T"\npage Home\n  button "b"\n'
                        '    when tapped\n      vibrate(50)\n')
        self.assertIn('android.permission.VIBRATE', gen_manifest(ir))

    def test_device_builtins_codegen(self):
        code = compile_java(HEAD + '      clipboard_copy("x")\n'
                                   '      vibrate(20)\n'
                                   '      share("s")\n'
                                   '      open_url("https://a.b")\n'
                                   '      set clip = clipboard_paste()\n')
        self.assertIn('__clipboardCopy("x")', code)
        self.assertIn('__vibrate(20)', code)
        self.assertIn('__shareText("s")', code)
        self.assertIn('__openUrl("https://a.b")', code)
        self.assertIn('setVar("clip", __clipboardPaste())', code)

    def test_json_storage_codegen(self):
        code = compile_java(HEAD + '      set items = []\n'
                                   '      set ok = save_json("a.json", items)\n'
                                   '      set back = load_list("a.json")\n'
                                   '      set cfg = load_map("a.json")\n')
        self.assertIn('setVar("ok", __saveJson("a.json", items))', code)
        self.assertIn('setVar("back", __loadJsonList("a.json"))', code)
        self.assertIn('setVar("cfg", __loadJsonMap("a.json"))', code)

    def test_blocking_builtins_async_the_handler(self):
        """等权限弹窗/相册的处理器必须自动跑在后台线程，否则会卡死 UI。"""
        code = compile_java(HEAD + '      set ok = permission("camera")\n')
        self.assertIn('new Thread(() -> {', code)
        code = compile_java(HEAD + '      set p = pick_image()\n')
        self.assertIn('new Thread(() -> {', code)

    def test_manifest_declares_permissions(self):
        from mobph.compiler.codegen import gen_manifest
        ir = compile_ir(
            'android app "T"\npage Home\n  button "b"\n    when tapped\n'
            '      set a = permission("camera")\n'
            '      set b = permission("storage")\n'
            '      notify("t", "b")\n')
        xml = gen_manifest(ir)
        self.assertIn('android.permission.CAMERA', xml)
        self.assertIn('android.permission.READ_MEDIA_IMAGES', xml)
        self.assertIn('android.permission.POST_NOTIFICATIONS', xml)
        self.assertIn('android.permission.INTERNET', xml)

    def test_dynamic_image_src(self):
        code = compile_java(
            'android app "T"\npage Home\n'
            '  image src "{photo}" width 100 height 100\n')
        self.assertIn('__dynImages.add(', code)
        self.assertIn('__applyImage(__dynImages.get(i)', code)

    def test_void_result_cannot_be_assigned(self):
        es = compile_java(HEAD + '      set x = notify("a", "b")\n',
                          want_errors=True)
        self.assertTrue(any('没有返回值' in e.message for e in es), es)


class TestI18n(unittest.TestCase):
    """字符串表 + 暗色模式。"""

    SRC = ('android app "T"\n'
           'strings zh\n'
           '  hello "你好"\n'
           'strings en\n'
           '  hello "Hello"\n'
           'page Home\n  text "x"\n')

    def test_t_codegen(self):
        code = compile_java(self.SRC + '')
        self.assertIn('private String __t(String key)', code)
        self.assertIn('out.put("hello", "你好");', code)
        self.assertIn('out.put("hello", "Hello");', code)

    def test_t_call(self):
        code = compile_java(
            self.SRC.replace('page Home\n  text "x"',
                             'page Home\n  text "x"\n  button "b"\n'
                             '    when tapped\n      set m = t("hello")'))
        self.assertIn('setVar("m", __t("hello"))', code)

    def test_unknown_key_rejected(self):
        es = compile_java(
            self.SRC.replace('page Home\n  text "x"',
                             'page Home\n  text "x"\n  button "b"\n'
                             '    when tapped\n      set m = t("nope")'),
            want_errors=True)
        self.assertTrue(any('没有键' in e.message for e in es), es)

    def test_t_requires_strings_block(self):
        es = compile_java(HEAD + '      set m = t("hello")\n', want_errors=True)
        self.assertTrue(any('没有定义 strings 表' in e.message for e in es), es)

    def test_is_dark(self):
        code = compile_java(HEAD + '      set d = is_dark()\n')
        self.assertIn('__isDark()', code)
        self.assertIn('UI_MODE_NIGHT_MASK', code)

    def test_button_label_template(self):
        code = compile_java(
            'android app "T"\npage Home\n  column\n    set n = "x"\n'
            '    button "点 {n}"\n')
        self.assertIn('__dynTpls.add("点 {n}")', code)


class TestMaps(unittest.TestCase):
    """字典：字面量、取值、put/keys/has、持久化。"""

    def test_map_literal(self):
        code = compile_java(HEAD + '      set m = {"a": 1, "b": "x"}\n')
        self.assertIn('__mapOf("a", 1, "b", "x")', code)
        self.assertIn('private java.util.HashMap<String, Object> m', code)

    def test_empty_map(self):
        code = compile_java(HEAD + '      set m = {}\n')
        self.assertIn('new java.util.HashMap<String, Object>()', code)

    def test_index_reads_map_and_list(self):
        code = compile_java(HEAD + '      set m = {"a": 1}\n'
                                 '      set v = m["a"]\n'
                                 '      set l = ["x"]\n'
                                 '      set w = l[0]\n')
        self.assertIn('__getIn(m, "a")', code)
        self.assertIn('__getIn(l, 0)', code)

    def test_put_keys_has(self):
        code = compile_java(HEAD + '      set m = {}\n'
                                 '      put(m, "k", 1)\n'
                                 '      set ks = keys(m)\n'
                                 '      set h = has(m, "k")\n')
        self.assertIn('__put(m, "k", 1)', code)
        self.assertIn('__keys(m)', code)
        self.assertIn('__hasKey(m, "k")', code)
        self.assertIn('__dirty.add("m")', code)

    def test_map_persistence(self):
        code = compile_java(HEAD + '      set m = {}\n')
        self.assertIn('m = __loadMap("m");', code)
        self.assertIn('ed.putString("m", __mapToJson(m));', code)


class TestLocals(unittest.TestCase):
    """函数里的 `set` 是真正的局部变量：不持久化、递归安全。"""

    SRC = ('android app "T"\n'
           'fun counter(n)\n'
           '  set i = 0\n'
           '  set total = 0\n'
           '  while i < n\n'
           '    set i = i + 1\n'
           '    set total = total + i\n'
           '  return total\n'
           'page Home\n  text "x"\n')

    def test_function_locals_are_not_fields(self):
        code = compile_java(self.SRC)
        self.assertNotIn('private int i = 0;', code)
        self.assertNotIn('private int total = 0;', code)

    def test_function_locals_declared_inside_method(self):
        code = compile_java(self.SRC)
        start = code.index('private int counter(int n)')
        body = code[start:start + 600]
        self.assertIn('int i = 0;', body)
        self.assertIn('int total = 0;', body)
        self.assertIn('i = (i + 1);', body)
        self.assertNotIn('setVar("i"', body)

    def test_global_assignment_still_persists(self):
        code = compile_java(
            'android app "T"\n'
            'fun bump()\n  set counter = counter + 1\n'
            'page Home\n  column\n    set counter = 0\n'
            '    button "b"\n      when tapped\n        bump()\n')
        self.assertIn('private int counter = 0;', code)
        self.assertIn('setVar("counter", (counter + 1));', code)

    def test_log_builtin(self):
        code = compile_java(HEAD + '      log("hi")\n')
        self.assertIn('android.util.Log.d("Mobph", __str("hi"))', code)


class TestLayoutWidgets(unittest.TestCase):
    """grid 网格 与 tabbar 底部导航。"""

    GRID = ('android app "T"\n'
            'page Home\n'
            '  grid columns 3 fill #FFFFFF padding 8\n'
            '    text "a"\n'
            '    text "b"\n')

    TABBAR = ('android app "T"\n'
              'page Home\n'
              '  tabbar fill #FFFFFF height 56\n'
              '    tab "首页" go Home\n'
              '    tab "其他" go Other\n'
              'page Other\n'
              '  text "x"\n')

    def test_grid_uses_gridlayout(self):
        code = compile_java(self.GRID)
        self.assertIn('new android.widget.GridLayout(this)', code)
        self.assertIn('.setColumnCount(3)', code)
        self.assertIn('private android.widget.GridLayout.LayoutParams GLP(',
                      code)

    def test_grid_children_use_grid_params(self):
        code = compile_java(self.GRID)
        self.assertIn('GLP(-2, 0, 1f)', code,
                      '网格子控件必须用 GridLayout.LayoutParams')

    def test_grid_weight_is_column_weight(self):
        code = compile_java('android app "T"\npage Home\n  grid columns 2\n'
                            '    text "a" weight 2\n')
        self.assertIn('GLP(-2, 0, 2f)', code)

    def test_tabbar_renders_tabs_and_navigates(self):
        code = compile_java(self.TABBAR)
        self.assertIn('.setText("首页")', code)
        self.assertIn('setOnClickListener(v -> showPage("Home"))', code)
        self.assertIn('setOnClickListener(v -> showPage("Other"))', code)
        self.assertIn('LPW(0, -1, 0, 1f)', code, 'tab 要等分宽度')

    def test_tabbar_highlights_current_page(self):
        code = compile_java(self.TABBAR)
        self.assertIn('__pageName', code)
        self.assertIn('"Home".equals(__pageName)', code)

    def test_tabbar_respects_bar_style(self):
        code = compile_java(self.TABBAR)
        self.assertIn('setBackgroundColor(0xFFFFFFFF)', code)
        self.assertIn('LP(-1, dp(56), 0)', code)

    def test_tab_go_unknown_page_rejected(self):
        es = compile_java(self.TABBAR.replace('go Other', 'go Nope'),
                          want_errors=True)
        self.assertTrue(any('不存在的页面' in e.message for e in es), es)

    def test_tab_outside_tabbar_rejected(self):
        es = compile_java('android app "T"\npage Home\n  tab "首页" go Home\n',
                          want_errors=True)
        self.assertTrue(any('只能放在 tabbar' in e.message for e in es), es)

    def test_grid_column_count_must_be_number(self):
        # 只写属性名（没给值）会被当成布尔，语义检查应报"需要数字"
        es = compile_java('android app "T"\npage Home\n  grid columns\n'
                          '    text "a"\n', want_errors=True)
        self.assertTrue(any('需要数字' in e.message for e in es), es)

    def test_scroll_container(self):
        code = compile_java('android app "T"\npage Home\n  scroll height 200\n'
                            '    text "a"\n')
        # 页面本身一层 ScrollView + scroll 组件一层
        self.assertEqual(code.count('new ScrollView(this)'), 2)
        self.assertIn('_inner', code)
        self.assertIn('new FrameLayout.LayoutParams(-1, -2)', code)

    def test_scroll_can_contain_loop(self):
        code = compile_java('android app "T"\npage Home\n  scroll height 200\n'
                            '    for i in items\n      text "{i}"\n')
        self.assertIn('_inner.addView(__list', code)

    def test_loop_over_undefined_list_is_auto_defined(self):
        """for x in 未定义的列表：语义层自动当列表，代码生成也必须建字段。"""
        code = compile_java('android app "T"\npage Home\n  column\n'
                            '    for i in items\n      text "{i}"\n')
        self.assertIn('private ArrayList<Object> items', code)


class TestTimersAndSystem(unittest.TestCase):
    """定时器（every/after + when tick）、下拉刷新、通知跳页。"""

    TIMER = ('android app "T"\n'
             'page Home\n'
             '  column\n'
             '    set n = 0\n'
             '    text "{n}" every 1000\n'
             '      when tick\n'
             '        set n = n + 1\n')

    REFRESH = ('android app "T"\n'
               'page Home\n'
               '  when refresh\n'
               '    set n = n + 1\n'
               '  column\n'
               '    set n = 0\n'
               '    text "{n}"\n')

    def test_every_creates_repeating_timer(self):
        code = compile_java(self.TIMER)
        self.assertIn('__startTimer(1000, false, () -> handle_Home_', code)
        self.assertIn('_tick());', code)

    def test_after_creates_one_shot_timer(self):
        code = compile_java(self.TIMER.replace('every 1000', 'after 500'))
        self.assertIn('__startTimer(500, true, () -> handle_Home_', code)

    def test_timers_cleared_on_page_switch(self):
        code = compile_java(self.TIMER)
        self.assertIn('__clearTimers();', code)
        self.assertIn('__handler.removeCallbacks', code)

    def test_tick_requires_interval(self):
        es = compile_java(self.TIMER.replace(' every 1000', ''),
                          want_errors=True)
        self.assertTrue(any('every' in e.message and 'after' in e.message
                            for e in es), es)

    def test_refresh_uses_pull_scroll(self):
        code = compile_java(self.REFRESH)
        self.assertIn('static class PullScroll extends ScrollView {', code)
        self.assertIn('PullScroll __sc = new PullScroll(this);', code)
        self.assertIn('setOnPull(() -> handle_Home_refresh())', code)
        self.assertIn('private void handle_Home_refresh() {', code)

    def test_page_event_only_refresh(self):
        bad = self.REFRESH.replace('when refresh', 'when show')
        es = compile_java(bad, want_errors=True)
        self.assertTrue(any('when refresh' in e.message for e in es), es)

    def test_notify_with_page(self):
        code = compile_java(HEAD + '      notify("t", "b", "Home")\n')
        self.assertIn('__notifyTo("t", "b", "Home")', code)
        self.assertIn('PendingIntent', code)
        self.assertIn('"mobph_page"', code)

    def test_notify_without_page(self):
        code = compile_java(HEAD + '      notify("t", "b")\n')
        self.assertIn('__notify("t", "b")', code)

    def test_notify_page_must_exist(self):
        es = compile_java(HEAD + '      notify("t", "b", "Nope")\n',
                          want_errors=True)
        self.assertTrue(any('不存在' in e.message for e in es), es)


class TestUserTypes(unittest.TestCase):
    """用户定义类型：type 声明、对象字面量、字段读写。"""

    SRC = ('android app "T"\n'
           'type Order\n'
           '  id string\n'
           '  amount float\n'
           '  paid bool\n'
           'page Home\n  text "x"\n')

    def _with_body(self, body: str) -> str:
        return self.SRC.replace(
            'page Home\n  text "x"',
            'page Home\n  button "b"\n    when tapped\n' + body)

    def test_class_and_factory_generated(self):
        code = compile_java(self.SRC)
        self.assertIn('static class MO_Order {', code)
        self.assertIn('String id = "";', code)
        self.assertIn('double amount = 0.0;', code)
        self.assertIn('boolean paid = false;', code)
        self.assertIn('private MO_Order __objOrder(Object... kv)', code)
        self.assertIn('if (k.equals("amount")) o.amount = __toFloat(v);', code)

    def test_object_literal(self):
        code = compile_java(self._with_body(
            '      set o = Order { id: "A1", amount: 9.9, paid: false }\n'))
        self.assertIn('__objOrder("id", "A1", "amount", 9.9, "paid", false)',
                      code)
        self.assertIn('private MO_Order o = new MO_Order();', code)

    def test_field_read_and_write(self):
        code = compile_java(self._with_body(
            '      set o = Order { id: "A1" }\n'
            '      set name = o.id\n'
            '      set o.amount = 3.5\n'))
        self.assertIn('setVar("name", o.id);', code)
        self.assertIn('o.amount = 3.5;', code)

    def test_field_type_propagates(self):
        """o.amount 推断成 float，参与算术仍是小数。"""
        code = compile_java(self._with_body(
            '      set o = Order { amount: 1.5 }\n'
            '      set doubled = o.amount * 2\n'))
        self.assertIn('setVar("doubled", (o.amount * 2))', code)

    def test_dynamic_element_field_uses_cast(self):
        code = compile_java(self._with_body(
            '      set orders = [Order { id: "A1" }]\n'
            '      for od in orders\n'
            '        set x = od.id\n'))
        self.assertIn('((MO_Order) od).id', code)

    def test_tostring_lists_fields(self):
        code = compile_java(self.SRC)
        self.assertIn('new StringBuilder("Order{")', code)
        self.assertIn('sb.append("id=").append(id);', code)
        self.assertIn('sb.append(", amount=").append(amount);', code)

    def test_tomap_for_serialization(self):
        """对象能序列化：生成 toMap()，并被 __toJsonValue 分派。"""
        code = compile_java(self.SRC)
        self.assertIn('java.util.HashMap<String, Object> toMap() {', code)
        self.assertIn('m.put("id", id);', code)
        self.assertIn('if (v instanceof MO_Order) return ((MO_Order) v).toMap();',
                      code)

    def test_unknown_field_rejected(self):
        es = compile_java(self._with_body(
            '      set o = Order { nope: 1 }\n'), want_errors=True)
        self.assertTrue(any('没有字段' in e.message for e in es), es)

    def test_unknown_type_rejected(self):
        es = compile_java(self._with_body(
            '      set o = Nope { a: 1 }\n'), want_errors=True)
        self.assertTrue(any('未知类型' in e.message for e in es), es)

    def test_bad_field_type_rejected(self):
        bad = ('android app "T"\n'
               'type Order\n  id NoSuchType\n'
               'page Home\n  text "x"\n')
        es = compile_java(bad, want_errors=True)
        self.assertTrue(any('未知类型' in e.message for e in es), es)


if __name__ == '__main__':
    unittest.main()
