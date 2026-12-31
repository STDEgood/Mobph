/* CodeMirror 5 mode for Mobph.  The word lists come from the compiler. */
(function (CodeMirror) {
  'use strict';

  var sets = {
    widgets: new Set(),
    keywords: new Set(),
    events: new Set(),
    props: new Set(),
    builtins: new Set(),
    types: new Set(),
    extra: new Set(),
  };

  window.setMobphLanguageData = function (data) {
    if (!data) return;
    sets.widgets = new Set(data.widgets || []);
    sets.keywords = new Set(data.keywords || []);
    sets.events = new Set(data.events || []);
    sets.props = new Set(data.props || []);
    sets.builtins = new Set(data.builtins || []);
    sets.types = new Set(data.types || []);
    sets.extra = new Set(data.extraKeywords || []);
  };

  function classify(word, prevWord) {
    if (sets.widgets.has(word)) return 'tag';
    if (sets.keywords.has(word)) return 'keyword';
    if (sets.events.has(word)) return 'attribute';
    if (sets.types.has(word)) return 'type';
    if (sets.props.has(word)) return 'property';
    if (sets.builtins.has(word)) return 'builtin';
    if (sets.extra.has(word)) return 'keyword';
    if (prevWord === 'page' || prevWord === 'fun' ||
        prevWord === 'type' || prevWord === 'import') {
      return 'def';
    }
    return null;
  }

  CodeMirror.defineMode('mobph', function () {
    return {
      lineComment: '//',
      startState: function () {
        return { inString: false, prevWord: '' };
      },
      token: function (stream, state) {
        if (stream.sol()) {
          state.prevWord = '';
          state.inString = false;
        }
        if (stream.eatSpace()) return null;

        if (stream.match(/^\/\/.*/)) return 'comment';

        if (state.inString) {
          if (stream.match(/^[^"\\{]+/)) return 'string';
          if (stream.match(/^\\./)) return 'string';
          if (stream.match(/^\{[^}]*\}/)) return 'variable-2';
          if (stream.match(/^"/)) {
            state.inString = false;
            return 'string';
          }
          stream.next();
          return 'string';
        }

        if (stream.match(/^"/)) {
          state.inString = true;
          return 'string';
        }

        if (stream.match(/^#(?:[0-9A-Fa-f]{3,4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})\b/)) {
          return 'atom';
        }
        if (stream.match(/^(?:\d+(?:\.\d+)?|\.\d+)%?/)) return 'number';

        if (stream.match(/^[A-Za-z_]\w*/)) {
          var word = stream.current();
          var kind = classify(word, state.prevWord);
          state.prevWord = word;
          return kind;
        }

        var ch = stream.next();
        if ('+-*/%<>=!&|'.indexOf(ch) >= 0) return 'operator';
        if ('()[]{}'.indexOf(ch) >= 0) return 'bracket';
        if (ch === ',' || ch === '.') return 'punctuation';
        return null;
      },
    };
  });
})(window.CodeMirror);
