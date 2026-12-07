<template>
  <div class="research-diagnosis">
    <!-- 工具栏 -->
    <ResearchToolbar
      v-model:selected-device-id="selectedDeviceId"
      v-model:selected-batch-index="selectedBatchIndex"
      v-model:selected-channel="selectedChannel"
      v-model:run-mode="runMode"
      v-model:selected-method="selectedMethod"
      v-model:denoise="denoise"
      v-model:profile="profile"
      v-model:target-fault="targetFault"
      v-model:comb-frequencies="combFrequencies"
      v-model:comb-is-stable="combIsStable"
      v-model:rot-frequency="rotFrequency"
      v-model:composite-alignment="compositeAlignment"
      :devices="devices"
      :batches="currentBatches"
      :channels="currentChannels"
      :bearing-method-group="bearingMethodGroup"
      :gear-method-group="gearMethodGroup"
      :planetary-method-group="planetaryMethodGroup"
      :composite-method-group="compositeMethodGroup"
      :neural-method-group="neuralMethodGroup"
      :current-speed-ratio="currentSpeedRatio"
      :loading="loading"
      :can-run="canRun"
      @run="runAnalysis"
      @goto-data="gotoDataView"
    />

    <el-alert v-if="currentMechanics" type="info" :closable="false"
      :title="`当前测点配置：${currentMechanics.profile || '设备手工参数'} · 实存 ${currentChannels.length} 路`">
      <template #default>
        <span>轴承：n={{ currentMechanics.bearing_params.n ?? '未知' }}，d={{ currentMechanics.bearing_params.d ?? '未知' }} mm，D={{ currentMechanics.bearing_params.D ?? '未知' }} mm，α={{ currentMechanics.bearing_params.alpha ?? '未知' }}°；</span>
        <span v-if="currentMechanics.gear_teeth.input != null">定轴齿轮：{{ currentMechanics.gear_teeth.input }} / {{ currentMechanics.gear_teeth.output }} 齿；</span>
        <span>轴速比：{{ currentSpeedRatio ?? '未知' }}。方法评估依据当前测点信号与机械配置，数据名称中的故障标签不代替判定。</span>
      </template>
    </el-alert>

    <!-- 方法说明提示 -->
    <div v-if="runMode === 'single' && selectedMethodInfo" class="method-desc-card">
      <el-tag :type="methodCategoryTag" size="small">{{ selectedMethodInfo.label }}</el-tag>
      <span class="method-desc-text">{{ selectedMethodInfo.description }}</span>
    </div>

    <el-alert v-if="result?.configuration" type="info" :closable="false" style="margin: 12px 0"
      :title="`本次诊断配置来源：${result.configuration.profile || '共用 YAML + 设备手工参数'}`"
      :description="`配置文件：${(result.configuration.source_files || []).join(' → ')}`" />

    <!-- 全方法/集成诊断摘要 -->
    <div v-if="result && runMode !== 'single'" class="summary-band">
      <div class="metric">
        <span class="label">状态</span>
        <el-tag :type="getDiagnosisView(result).tagType" size="large">{{ getDiagnosisView(result).text }}</el-tag>
      </div>
      <div class="metric"><span class="label">健康度</span><strong class="num" :style="{ color: getDiagnosisView(result).color }">{{ getDiagnosisView(result).scoreText }}</strong></div>
      <div class="metric"><span class="label">评估覆盖</span><strong>{{ coverageText(result.coverage) }}</strong></div>
      <div class="metric"><span class="label">转频</span><strong class="num">{{ result.rot_freq_hz ?? '-' }} Hz</strong></div>
      <p class="score-note">健康度是指标扣分汇总；状态由有效证据严重度决定，分数不是正常概率。不可评估的方法不作为正常证据。</p>
    </div>

    <!-- 单方法结果摘要 -->
    <div v-if="result && runMode === 'single'" class="summary-band">
      <div class="metric">
        <span class="label">方法</span>
        <el-tag :type="methodCategoryTag" size="large">{{ result.requested_method ? result.method.toUpperCase() + '（' + result.requested_method.toUpperCase() + ' 未指定目标）' : selectedMethodInfo?.label || selectedMethod }}</el-tag>
      </div>
      <div v-if="selectedMethodInfo?.category !== 'neural'" class="metric"><span class="label">测点轴转频</span><strong class="num">{{ result.rot_freq_hz ?? '-' }} Hz</strong></div>
      <div class="metric" v-if="result.health_score != null"><span class="label">健康度</span><strong class="num" :style="{ color: getDiagnosisView(result).color }">{{ getDiagnosisView(result).scoreText }}</strong></div>
      <div v-if="selectedMethodInfo?.category !== 'composite' && selectedMethodInfo?.category !== 'neural'" class="metric">
        <span class="label">诊断结论</span><el-tag :type="getDiagnosisView(result).tagType">{{ getDiagnosisView(result).text }}</el-tag>
      </div>
      <div class="metric" v-if="selectedMethodInfo?.category === 'composite'">
        <span class="label">诊断结论</span><el-tag type="info">未知 · 仅供研究</el-tag>
      </div>
      <div class="metric" v-else-if="selectedMethodInfo?.category === 'bearing' || result.is_planetary">
        <span class="label">方法评估</span>
        <el-tag :type="evaluationStatusType(result.evaluation_status)">
          {{ evaluationStatusText(result.evaluation_status) }}
        </el-tag>
      </div>
      <p v-if="result.health_score != null" class="score-note">健康度是指标扣分汇总，分数不是正常概率；具体结论与触发阈值见方法评估。</p>
    </div>

    <el-empty v-if="!result && !loading" :description="runMode === 'single' ? '请选择分析方法后运行' : '请点击运行开始诊断'" />

    <!-- ========== 单方法结果详情 ========== -->
    <SingleResultPanels
      v-if="result && runMode === 'single'"
      :result="result"
      :selected-method-info="selectedMethodInfo"
    />

    <!-- ========== 全方法/集成诊断结果详情 ========== -->
    <EnsembleResultPanels
      v-if="result && runMode !== 'single'"
      :result="result"
    />
  </div>
</template>

<script setup>
import ResearchToolbar from '../components/research/ResearchToolbar.vue'
import SingleResultPanels from '../components/research/SingleResultPanels.vue'
import EnsembleResultPanels from '../components/research/EnsembleResultPanels.vue'
import { useResearchDiagnosis } from '../composables/useResearchDiagnosis'
import { evaluationStatusType, evaluationStatusText } from '../utils/researchDisplay'
import { getDiagnosisView } from '../utils/diagnosisStatus'
const coverageText = value => ({ complete: '完整', partial: '部分', none: '无有效证据' })[value] || '未知'

const {
  devices, selectedDeviceId, selectedBatchIndex, selectedChannel,
  runMode, selectedMethod, denoise, profile, loading, result,
  targetFault, combFrequencies, combIsStable, rotFrequency, compositeAlignment,
  currentBatches, currentChannels, currentMechanics, currentSpeedRatio, canRun,
  bearingMethodGroup, gearMethodGroup, planetaryMethodGroup, compositeMethodGroup, neuralMethodGroup,
  selectedMethodInfo, methodCategoryTag,
  runAnalysis, gotoDataView,
} = useResearchDiagnosis()
</script>

<style scoped>
.research-diagnosis {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* 方法说明提示：主色浅底的信息条 */
.method-desc-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  background: var(--color-primary-soft);
  border: 1px solid var(--brand-200);
  border-radius: var(--radius-md);
}

.method-desc-text {
  color: var(--text-regular);
  font-size: 14px;
  line-height: 1.5;
}

/* 结果摘要带：卡片化承载关键指标 */
.summary-band {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 12px;
  padding: 18px 20px;
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
}

.metric {
  min-height: 68px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 8px;
}

.label { color: var(--text-secondary); font-size: 13px; }
.metric strong { font-size: 20px; color: var(--text-primary); font-variant-numeric: tabular-nums; }
.score-note { grid-column: 1 / -1; margin: 0; color: var(--text-secondary); font-size: 13px; }

.fault-label-metric {
  grid-column: 1 / -1;
  min-height: auto;
}
.fault-label-text {
  font-size: 16px !important;
  word-break: break-all;
}

@media (max-width: 1100px) {
  .summary-band { grid-template-columns: 1fr; }
}
</style>
