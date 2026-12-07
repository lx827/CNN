const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { createRequire } = require('node:module')
const path = require('node:path')
const test = require('node:test')
const vm = require('node:vm')
const vue = createRequire(path.resolve(__dirname, '../package.json'))('vue')
const source = readFileSync(path.resolve(__dirname, '../src/composables/useResearchDiagnosis.js'), 'utf8')
  .replace(/^import[^\n]*\r?\n/gm, '').replace(/^export const /gm, 'const ')
  .replace('export function useResearchDiagnosis()', 'globalThis.useResearchDiagnosis = function useResearchDiagnosis()')
const flush = async () => { await new Promise(resolve => setImmediate(resolve)); await vue.nextTick() }
const plain = value => JSON.parse(JSON.stringify(value))

function harness({ query = {}, methodResponse } = {}) {
  const requests = []
  const devices = [
    { device_id: 'CQU', channel_count: 4, channel_names: { 3: '测点6-3' }, batches: [
      { batch_index: 101, channels: [1, 2, 3, 4], motor_rpm: 200 },
      { batch_index: 102, channels: [4], motor_rpm: 600 },
    ] },
    { device_id: 'OTHER', channel_count: 3, batches: [{ batch_index: 1, channels: [1, 2, 3] }] },
  ]
  const context = {
    ...vue, console, useRoute: () => ({ query }), useRouter: () => ({ push() {} }),
    ElMessage: { error() {}, warning() {} }, formatErrorMessage: String,
    getAllDeviceData: async () => ({ data: devices }),
    getDeviceConfig: async deviceId => ({ data: { device_id: deviceId,
      resolved_channels: { 3: { bearing_params: { reference_speed_ratio: 2 }, gear_teeth: { input: 40, output: 80 } } },
    } }),
    getMethodInfo: async () => ({ data: { neural: { category: 'neural', label: '神经网络识别' }, envelope: { category: 'bearing' } } }),
    getChannelMethodAnalysis: async (...args) => { requests.push(args); return methodResponse ? methodResponse() : { data: { method: args[3] } } },
    getChannelResearchAnalysis: async (...args) => { requests.push(args); return { data: {} } },
    runCompositeResearch: async () => ({ data: {} }), buildCompositeRequest() {},
  }
  vm.runInNewContext(source, context, { filename: 'useResearchDiagnosis.js' })
  const renderer = vue.createRenderer({ createElement: () => ({ children: [] }), createText: text => ({ text }), createComment: () => ({}), insert: (c, p) => p.children.push(c), remove() {}, setText() {}, setElementText() {}, parentNode: () => null, nextSibling: () => null, patchProp() {} })
  let state
  const app = renderer.createApp({ setup: () => { state = context.useResearchDiagnosis(); return () => vue.h('div') } })
  app.mount({ children: [] })
  return { app, get state() { return state }, requests }
}

test('高级诊断保留路由CH3，四通道/三通道/稀疏批次按实际通道切换', async t => {
  const h = harness({ query: { device_id: 'CQU', batch_index: '101', channel: '3' } })
  t.after(() => h.app.unmount()); await flush()
  assert.equal(h.state.selectedChannel.value, 3)
  assert.equal(h.state.currentChannels.value.length, 4)
  assert.equal(h.state.currentSpeedRatio.value, 2)
  assert.equal(h.state.rotFrequency.value, 200 / 60)
  await h.state.runAnalysis()
  assert.equal(h.requests[0][2], 3)
  assert.equal(h.requests[0][4].reference_rot_freq_hz, 200 / 60)
  assert.equal(h.requests[0][4].rot_freq_hz, undefined, '电机Hz交给后端只换算一次')
  h.state.selectedBatchIndex.value = 102; await flush()
  assert.deepEqual(plain(h.state.currentChannels.value.map(channel => channel.value)), [4])
  assert.equal(h.state.selectedChannel.value, 4)
  assert.equal(h.state.rotFrequency.value, 10)
  h.state.selectedDeviceId.value = 'OTHER'; await flush()
  assert.deepEqual(plain(h.state.currentChannels.value.map(channel => channel.value)), [1, 2, 3])
  assert.equal(h.state.currentMechanics.value, null)
})

test('独立神经推理不传机械前处理参数，切换通道不展示旧请求结果', async t => {
  let resolve
  const h = harness({ methodResponse: () => new Promise(done => { resolve = done }) })
  t.after(() => h.app.unmount()); await flush()
  h.state.selectedMethod.value = 'neural'; h.state.denoise.value = 'vmd'; await flush()
  assert.equal(h.state.neuralMethodGroup.value[0].key, 'neural')
  const pending = h.state.runAnalysis(); await flush()
  assert.equal(h.requests[0][3], 'neural')
  assert.deepEqual(plain(h.requests[0][4]), {})
  h.state.selectedChannel.value = 3; await flush()
  resolve({ data: { method: 'neural', channel: 1 } }); await pending
  assert.equal(h.state.result.value, null)
  assert.equal(h.state.loading.value, false)
})
