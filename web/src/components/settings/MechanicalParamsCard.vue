<template>
  <el-card class="settings-card" shadow="never">
    <template #header>
      <div class="card-header">
        <span>机械参数配置</span>
        <el-text type="info" size="small">用于阶次跟踪与故障诊断</el-text>
      </div>
    </template>

    <el-form label-width="160px" style="max-width: 700px">
      <el-alert
        type="info"
        :closable="false"
        style="margin-bottom: 16px"
      >
        配置齿轮齿数和轴承几何参数后，系统可在频谱/包络/阶次分析中自动标定故障特征频率。
      </el-alert>

      <el-form-item label="诊断配置来源">
        <el-select v-model="form.bearing_params.diagnosis_profile" @change="$emit('profile-change')" style="width: 100%">
          <el-option label="共用 YAML + 设备手工参数" value="" />
          <el-option v-for="profile in diagnosisProfiles" :key="profile.id" :label="profile.label" :value="profile.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="当前保存来源"><el-text>{{ savedProfileLabel }}</el-text></el-form-item>
      <el-alert type="info" :closable="false" style="margin-bottom: 16px">
        选择来源会将该来源机械参数加载到表单，保存后生效。生效顺序：共用 YAML → 所选来源 YAML → 设备 / 通道手工参数 → 本次请求参数。
        保存来源或机械参数变更会清理该设备的旧诊断缓存，请在数据查看页重新诊断批次。
      </el-alert>
      <template v-if="selectedProfile">
        <el-form-item label="来源说明"><el-text>{{ selectedProfile.description }}</el-text></el-form-item>
        <el-form-item label="来源采样率"><el-text>{{ selectedProfile.sampling.sample_rate_hz ?? '未提供' }} Hz；实际分析使用波形记录采样率</el-text></el-form-item>
        <el-form-item label="来源机械参数"><el-button @click="$emit('load-profile')">加载机械参数到表单</el-button></el-form-item>
        <el-text type="info" size="small">加载会替换各通道的机械参数覆盖；未知几何保持为空，采集采样率不变。</el-text>
        <el-collapse style="margin: 12px 0">
          <el-collapse-item title="查看 YAML 合并后的配置字段" name="profile-fields">
            <pre class="profile-fields">{{ JSON.stringify({ source_files: selectedProfile.source_files, sampling: selectedProfile.sampling, mechanics: selectedProfile.mechanics, analysis: selectedProfile.analysis, calibration: selectedProfile.calibration }, null, 2) }}</pre>
          </el-collapse-item>
        </el-collapse>
      </template>

      <el-tabs v-model="activeChannel">
        <el-tab-pane
          v-for="i in form.channel_ids || form.channel_count"
          :key="i"
          :label="channelNames[i] || `通道${i}`"
          :name="String(i)"
        >
          <el-form-item label="当前测点生效方法">
            <el-text>来源 {{ channelAnalysis[String(i)]?.profile || '共用 / 手工配置' }}；轴承 {{ channelAnalysis[String(i)]?.bearing_method || '共用默认' }}；齿轮 {{ channelAnalysis[String(i)]?.gear_method || '共用默认' }}</el-text>
          </el-form-item>
          <el-form-item label="测点轴速 / 电机轴速">
            <el-input-number v-model="form.bearing_params[String(i)].reference_speed_ratio" :min="0.001" :precision="3" controls-position="right"
              @change="value => form.gear_teeth[String(i)].reference_speed_ratio = value" />
            <el-text type="info" size="small">用于将电机参考转频换算到当前测点轴</el-text>
          </el-form-item>
          <el-divider content-position="left">齿轮参数</el-divider>
          <el-form-item label="齿轮结构">
            <el-select v-model="form.gear_teeth[String(i)].gear_type">
              <el-option label="定轴齿轮" value="fixed_axis" /><el-option label="简单行星排" value="planetary" />
            </el-select>
          </el-form-item>
          <template v-if="form.gear_teeth[String(i)].gear_type === 'planetary'">
            <el-form-item v-for="(label, key) in { sun: '太阳轮齿数', ring: '齿圈齿数', planet: '行星轮齿数', planet_count: '行星轮数量' }" :key="key" :label="label">
              <el-input-number v-model="form.gear_teeth[String(i)][key]" :min="key === 'planet_count' ? 1 : 2" :max="500" :step="1" :precision="0" />
            </el-form-item>
            <el-form-item label="转速参考轴">
              <el-select v-model="form.gear_teeth[String(i)].reference_axis" placeholder="明确选择">
                <el-option label="太阳轴" value="sun" /><el-option label="行星架" value="carrier" />
              </el-select>
            </el-form-item>
            <el-form-item label="固定构件">
              <el-select v-model="form.gear_teeth[String(i)].fixed_member" placeholder="明确选择"><el-option label="固定齿圈" value="ring" /></el-select>
            </el-form-item>
            <el-text type="info" size="small">齿圈齿数 = 太阳轮齿数 + 2 × 行星轮齿数；转速为所选参考轴 Hz。无健康基线时仅展示证据。</el-text>
          </template>
          <el-row v-else :gutter="16">
            <el-col :span="12">
              <el-form-item label="输入轴齿数">
                <el-input-number
                  v-model="form.gear_teeth[String(i)].input"
                  :min="1"
                  :max="200"
                  :step="1"
                  controls-position="right"
                  style="width: 140px"
                  placeholder="未配置"
                />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="输出轴齿数">
                <el-input-number
                  v-model="form.gear_teeth[String(i)].output"
                  :min="1"
                  :max="200"
                  :step="1"
                  controls-position="right"
                  style="width: 140px"
                  placeholder="未配置"
                />
              </el-form-item>
            </el-col>
          </el-row>

          <el-divider content-position="left">轴承参数</el-divider>
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="滚子数 n">
                <el-input-number
                  v-model="form.bearing_params[String(i)].n"
                  :min="1"
                  :max="50"
                  :step="1"
                  controls-position="right"
                  style="width: 140px"
                  placeholder="未配置"
                />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="滚子直径 d (mm)">
                <el-input-number
                  v-model="form.bearing_params[String(i)].d"
                  :min="0.1"
                  :max="100"
                  :step="0.01"
                  :precision="2"
                  controls-position="right"
                  style="width: 140px"
                  placeholder="未配置"
                />
              </el-form-item>
            </el-col>
          </el-row>
          <el-row :gutter="16">
            <el-col :span="12">
              <el-form-item label="节径 D (mm)">
                <el-input-number
                  v-model="form.bearing_params[String(i)].D"
                  :min="1"
                  :max="500"
                  :step="0.01"
                  :precision="2"
                  controls-position="right"
                  style="width: 140px"
                  placeholder="未配置"
                />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="接触角 α (°)">
                <el-input-number
                  v-model="form.bearing_params[String(i)].alpha"
                  :min="0"
                  :max="45"
                  :step="1"
                  controls-position="right"
                  style="width: 140px"
                  placeholder="未配置"
                />
              </el-form-item>
            </el-col>
          </el-row>
        </el-tab-pane>
      </el-tabs>

      <el-divider />
      <el-form-item>
        <el-button type="primary" :loading="savingMechanical" @click="$emit('save')">
          <el-icon><Check /></el-icon>
          保存机械参数
        </el-button>
        <el-button @click="$emit('reset')">重置</el-button>
        <el-button type="warning" @click="$emit('sync')">
          <el-icon><CopyDocument /></el-icon>
          仅同步轴承几何到所有通道
        </el-button>
      </el-form-item>
    </el-form>
  </el-card>
</template>

<script setup>
defineProps({
  form: { type: Object, required: true },
  channelNames: { type: Object, default: () => ({}) },
  savingMechanical: { type: Boolean, default: false },
  diagnosisProfiles: { type: Array, default: () => [] },
  selectedProfile: { type: Object, default: null },
  savedProfileLabel: { type: String, default: '共用 YAML + 设备手工参数' },
  channelAnalysis: { type: Object, default: () => ({}) },
})

const activeChannel = defineModel('activeChannel', { type: String, default: '1' })

defineEmits(['save', 'reset', 'sync', 'load-profile', 'profile-change'])
</script>

<style scoped>
.profile-fields { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 360px; overflow-y: auto; }
/* 卡片头部使用全局 .card-header 工具类 */
.settings-card {
  margin-top: 20px;
}
</style>
