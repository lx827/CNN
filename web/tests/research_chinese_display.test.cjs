const test = require('node:test')
const assert = require('node:assert/strict')
const path = require('node:path')

test('中文诊断标签隐藏内部编号、参数路径和原始英文枚举', async () => {
  const display = await import('../src/utils/researchDisplay.js')
  assert.equal(display.profileLabel('cqu'), '重庆大学试验台')
  assert.equal(display.objectLabel('ch3/gear'), '测点3 · 齿轮')
  assert.equal(display.methodLabel('none:envelope'), '标准包络分析')
  assert.equal(display.methodLabel('none:advanced'), '齿轮高级指标')
  assert.equal(display.reasonLabel('maximum_iterations_reached'), '达到迭代上限，尚未收敛')
  assert.equal(display.metricLabel('order_kurtosis', 'value'), '阶次谱峭度')
  const translated = display.diagnosticText('评估结论：warning；覆盖：complete。测点3 / ch3/gear / advanced / gear_anomaly。order_kurtosis.value=87.2772 > 73.4435。')
  assert.match(translated, /预警.*完整.*测点3齿轮.*齿轮高级指标.*阶次谱峭度=87.2772 > 73.4435/)
  assert.doesNotMatch(translated, /warning|complete|ch3\/gear|advanced|gear_anomaly|order_kurtosis|\.value/)
})

test('真实研究结果组件只显示中文对象、方法摘要和阈值，保留不可判定与原始数值', async () => {
  const { createServer } = await import('vite')
  const server = await createServer({ configFile: false, root: path.resolve(__dirname, '..'), logLevel: 'error',
    plugins: [(await import('@vitejs/plugin-vue')).default()], server: { middlewareMode: true, hmr: false }, appType: 'custom' })
  try {
    const { createSSRApp } = await import('vue')
    const { renderToString } = await import('@vue/server-renderer')
    const { default: ElementPlus, ID_INJECTION_KEY, ZINDEX_INJECTION_KEY } = await import('element-plus')
    const { default: component } = await server.ssrLoadModule('/src/components/research/EnsembleResultPanels.vue')
    const local = { evaluation_status: 'evaluated', diagnosis_conclusion: 'warning', health_score: 91.6,
      evaluation: { indicators: { calibrated_gear: { rule_evaluations: [{ metric: 'order_kurtosis', field: 'value', direction: 'above', threshold: 73.4435, value: 87.2772, evaluable: true, warning: true }] } } } }
    const result = { evaluations: [{ object_id: 'gear', evaluation_status: 'evaluated', diagnosis_conclusion: 'warning',
      fusion: { groups: [{ evidence_ids: ['CQU-DEMO-109:101:ch3:none:gear:advanced'], dependencies: ['CQU-DEMO-109:101:ch3:gear:raw_signal'] }] } }],
      gear_results: { 'none:advanced': local }, bearing_results: { 'none:vmd_envelope': { evaluation_status: 'indeterminate', diagnosis_conclusion: 'unknown', health_score: null, reason: 'maximum_iterations_reached' } } }
    const app = createSSRApp(component, { result }).use(ElementPlus)
    app.provide(ID_INJECTION_KEY, { prefix: 100, current: 0 }); app.provide(ZINDEX_INJECTION_KEY, { current: 0 })
    const text = (await renderToString(app)).replace(/<[^>]+>/g, ' ')
    assert.match(text, /齿轮诊断/); assert.match(text, /齿轮高级指标/); assert.match(text, /阶次谱峭度/)
    assert.match(text, /91\.6/); assert.match(text, /87\.2772/); assert.match(text, /73\.4435/)
    assert.match(text, /不可判定/); assert.match(text, /尚未收敛/)
    assert.doesNotMatch(text, /CQU-DEMO|raw_signal|none:|maximum_iterations_reached|order_kurtosis|warning|bearing|gear/)
  } finally { await server.close() }
})
