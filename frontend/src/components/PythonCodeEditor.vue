<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  autocompletion,
  closeBrackets,
  closeBracketsKeymap,
  completionKeymap,
  type Completion,
  type CompletionContext,
} from '@codemirror/autocomplete'
import { defaultKeymap, history, historyKeymap, indentWithTab } from '@codemirror/commands'
import { python, pythonLanguage } from '@codemirror/lang-python'
import { bracketMatching, indentOnInput, indentUnit } from '@codemirror/language'
import { Compartment, EditorState } from '@codemirror/state'
import { oneDark } from '@codemirror/theme-one-dark'
import {
  drawSelection,
  EditorView,
  highlightActiveLine,
  highlightActiveLineGutter,
  highlightSpecialChars,
  keymap,
  lineNumbers,
  placeholder as placeholderExt,
} from '@codemirror/view'

const props = withDefaults(defineProps<{
  modelValue: string
  disabled?: boolean
  placeholder?: string
  minHeight?: string
  maxLength?: number
  ariaLabel?: string
}>(), {
  disabled: false,
  placeholder: '',
  minHeight: '220px',
  maxLength: 20000,
  ariaLabel: 'Python 代码编辑器',
})

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
  (e: 'run'): void
}>()

const NLP_PYTHON_COMPLETIONS: Completion[] = [
  // Python 常用内置与关键字
  { label: 'def', type: 'keyword', detail: '定义函数' },
  { label: 'class', type: 'keyword', detail: '定义类' },
  { label: 'return', type: 'keyword' },
  { label: 'import', type: 'keyword' },
  { label: 'from', type: 'keyword' },
  { label: 'for', type: 'keyword' },
  { label: 'while', type: 'keyword' },
  { label: 'if', type: 'keyword' },
  { label: 'elif', type: 'keyword' },
  { label: 'else', type: 'keyword' },
  { label: 'with', type: 'keyword' },
  { label: 'lambda', type: 'keyword' },
  { label: 'print', type: 'function', detail: '标准输出' },
  { label: 'input', type: 'function', detail: '读取标准输入' },
  { label: 'len', type: 'function' },
  { label: 'range', type: 'function' },
  { label: 'enumerate', type: 'function' },
  { label: 'sorted', type: 'function' },
  { label: 'zip', type: 'function' },
  { label: 'map', type: 'function' },
  { label: 'filter', type: 'function' },
  { label: 'sum', type: 'function' },
  { label: 'Counter', type: 'class', detail: 'collections.Counter 词频统计' },
  { label: 'defaultdict', type: 'class', detail: 'collections.defaultdict' },
  // NLP 常用库与 API
  { label: 'jieba', type: 'namespace', detail: '中文分词库' },
  { label: 'jieba.lcut', type: 'function', detail: '精确模式分词返回列表' },
  { label: 'jieba.cut', type: 'function', detail: '分词生成器' },
  { label: 'jieba.lcut_for_search', type: 'function', detail: '搜索引擎模式分词' },
  { label: 'jieba.posseg', type: 'namespace', detail: '词性标注' },
  { label: 'jieba.analyse', type: 'namespace', detail: 'TF-IDF / TextRank 关键词提取' },
  { label: 'numpy', type: 'namespace', detail: '数值计算库' },
  { label: 'np.array', type: 'function', detail: '创建数组' },
  { label: 'np.dot', type: 'function', detail: '向量/矩阵点积' },
  { label: 'np.linalg.norm', type: 'function', detail: '向量范数' },
  { label: 'np.mean', type: 'function' },
  { label: 'np.sum', type: 'function' },
  { label: 'np.argmax', type: 'function' },
  { label: 'sklearn', type: 'namespace', detail: 'scikit-learn 机器学习库' },
  { label: 'TfidfVectorizer', type: 'class', detail: 'sklearn.feature_extraction.text' },
  { label: 'CountVectorizer', type: 'class', detail: 'sklearn.feature_extraction.text' },
  { label: 'cosine_similarity', type: 'function', detail: 'sklearn.metrics.pairwise' },
  { label: 'MultinomialNB', type: 'class', detail: 'sklearn.naive_bayes 朴素贝叶斯' },
  { label: 'LogisticRegression', type: 'class', detail: 'sklearn.linear_model' },
  { label: 'accuracy_score', type: 'function', detail: 'sklearn.metrics' },
  { label: 'f1_score', type: 'function', detail: 'sklearn.metrics' },
  { label: 'nltk', type: 'namespace', detail: '自然语言处理工具包' },
  { label: 'nltk.word_tokenize', type: 'function', detail: '英文分词' },
  { label: 'nltk.sent_tokenize', type: 'function', detail: '英文分句' },
  { label: 'nltk.pos_tag', type: 'function', detail: '英文词性标注' },
  { label: 'nltk.corpus.stopwords', type: 'namespace', detail: '停用词表' },
  { label: 'WordNetLemmatizer', type: 'class', detail: 'nltk.stem 词形还原' },
  { label: 'PorterStemmer', type: 'class', detail: 'nltk.stem 词干提取' },
]

function nlpCompletionSource(context: CompletionContext) {
  const word = context.matchBefore(/[\w.]+/)
  if (!word || (word.from === word.to && !context.explicit)) return null
  return {
    from: word.from,
    options: NLP_PYTHON_COMPLETIONS,
    validFor: /^[\w.]*$/,
  }
}

const host = ref<HTMLDivElement | null>(null)
let view: EditorView | null = null
const editableCompartment = new Compartment()
const readOnlyCompartment = new Compartment()
const placeholderCompartment = new Compartment()
const themeCompartment = new Compartment()

function buildHeightTheme(minHeight: string) {
  return EditorView.theme({
    '&': {
      minHeight,
      borderRadius: '10px',
      border: '1px solid #2b3c4d',
      backgroundColor: '#15202b',
      fontSize: '13.5px',
      overflow: 'hidden',
    },
    '&.cm-focused': {
      outline: '2px solid #5269db',
      outlineOffset: '1px',
    },
    '.cm-scroller': {
      minHeight,
      maxHeight: '520px',
      overflow: 'auto',
      fontFamily: 'ui-monospace, SFMono-Regular, Consolas, "Liberation Mono", Menlo, monospace',
      lineHeight: '1.6',
    },
    '.cm-content': {
      padding: '10px 0',
      caretColor: '#8cb4ff',
    },
    '.cm-gutters': {
      backgroundColor: '#111a24',
      borderRight: '1px solid #243546',
      color: '#6e8398',
    },
    '.cm-activeLine': {
      backgroundColor: 'rgba(82, 105, 219, 0.14)',
    },
    '.cm-activeLineGutter': {
      backgroundColor: 'rgba(82, 105, 219, 0.22)',
      color: '#d4e2f0',
    },
  })
}

onMounted(() => {
  if (!host.value) return
  const state = EditorState.create({
    doc: props.modelValue,
    extensions: [
      lineNumbers(),
      highlightActiveLineGutter(),
      highlightSpecialChars(),
      history(),
      drawSelection(),
      indentOnInput(),
      indentUnit.of('    '),
      bracketMatching(),
      closeBrackets(),
      autocompletion(),
      highlightActiveLine(),
      python(),
      pythonLanguage.data.of({ autocomplete: nlpCompletionSource }),
      oneDark,
      themeCompartment.of(buildHeightTheme(props.minHeight)),
      placeholderCompartment.of(props.placeholder ? placeholderExt(props.placeholder) : []),
      editableCompartment.of(EditorView.editable.of(!props.disabled)),
      readOnlyCompartment.of(EditorState.readOnly.of(props.disabled)),
      EditorView.contentAttributes.of({
        'aria-label': props.ariaLabel,
        spellcheck: 'false',
      }),
      EditorState.changeFilter.of((tr) => tr.newDoc.length <= props.maxLength),
      keymap.of([
        {
          key: 'Mod-Enter',
          run: () => {
            if (!props.disabled) emit('run')
            return true
          },
        },
        ...closeBracketsKeymap,
        ...defaultKeymap,
        ...historyKeymap,
        ...completionKeymap,
        indentWithTab,
      ]),
      EditorView.updateListener.of((update) => {
        if (update.docChanged) {
          emit('update:modelValue', update.state.doc.toString())
        }
      }),
    ],
  })
  view = new EditorView({ state, parent: host.value })
})

watch(() => props.modelValue, (next) => {
  if (!view) return
  const current = view.state.doc.toString()
  if (next !== current) {
    view.dispatch({
      changes: { from: 0, to: current.length, insert: next },
    })
  }
})

watch(() => props.disabled, (disabled) => {
  if (!view) return
  view.dispatch({
    effects: [
      editableCompartment.reconfigure(EditorView.editable.of(!disabled)),
      readOnlyCompartment.reconfigure(EditorState.readOnly.of(disabled)),
    ],
  })
})

watch(() => props.placeholder, (placeholder) => {
  if (!view) return
  view.dispatch({
    effects: placeholderCompartment.reconfigure(placeholder ? placeholderExt(placeholder) : []),
  })
})

watch(() => props.minHeight, (minHeight) => {
  if (!view) return
  view.dispatch({
    effects: themeCompartment.reconfigure(buildHeightTheme(minHeight)),
  })
})

onBeforeUnmount(() => {
  view?.destroy()
  view = null
})
</script>

<template>
  <div ref="host" class="python-code-editor" :class="{ disabled }" />
</template>

<style scoped>
.python-code-editor {
  width: 100%;
  min-width: 0;
}
.python-code-editor.disabled {
  opacity: 0.78;
}
</style>
