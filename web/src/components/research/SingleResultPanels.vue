<template>
  <div class="result-grid">
    <NeuralPrediction v-if="selectedMethodInfo?.category === 'neural'" class="wide" :result="result.neural_prediction" />
    <CompositeResult v-if="selectedMethodInfo?.category === 'composite'" class="wide" :result="result" />
    <CalibrationEvidence v-if="result.calibration" class="wide" :result="result" />
    <!-- 轴承方法 -->
    <template v-if="selectedMethodInfo?.category === 'bearing'">
      <section class="panel">
        <div class="panel-title">方法分析结果</div>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="评估状态">
            <el-tag :type="evaluationStatusType(result.evaluation_status)" size="small">
              {{ evaluationStatusText(result.evaluation_status) }}
            </el-tag>
          </el-descriptions-item>
          <el-descriptions-item v-if="result.algorithm" label="实际算法">{{ methodLabel(result.algorithm) }}</el-descriptions-item>
          <el-descriptions-item v-if="result.reason || result.fallback_reason" label="适用条件">{{ reasonLabel(result.reason || result.fallback_reason) }}</el-descriptions-item>
          <el-descriptions-item label="实际频带">
            <template v-if="result.band">
              {{ fmt(result.band.low_hz) }} ~ {{ fmt(result.band.high_hz) }} Hz
              （中心 {{ fmt(result.band.center_hz) }} Hz，带宽 {{ fmt(result.band.width_hz) }} Hz）
            </template>
            <template v-else>-</template>
          </el-descriptions-item>
          <el-descriptions-item v-for="(value, name) in result.features" :key="name" :label="metricLabel(name)">
            {{ fmt(value) }}
          </el-descriptions-item>
        </el-descriptions>
      </section>
      <section v-if="result.evaluation_kind !== 'sc_scoh'" class="panel">
        <div class="panel-title">轴承包络评估指标</div>
        <el-empty v-if="bearingEvaluationItems.length === 0" description="暂无可评估的包络指标" :image-size="60" />
        <el-descriptions v-else :column="2" border size="small">
          <el-descriptions-item v-for="entry in bearingEvaluationItems" :key="entry.key" :label="metricLabel(entry.name)">
            <template v-if="entry.info && typeof entry.info === 'object'">
              <el-tag :type="rawIndicatorView(entry.info).type" size="small">
                {{ rawIndicatorView(entry.info).text }}
              </el-tag>
              <span v-if="entry.info.snr != null" style="margin-left:4px">SNR={{ fmt(entry.info.snr) }}</span>
              <span v-if="entry.info.value != null" style="margin-left:4px">值={{ fmt(entry.info.value) }}</span>
              <span v-if="entry.info.detected_hz != null" style="margin-left:4px">检出={{ fmt(entry.info.detected_hz) }}Hz</span>
            </template>
            <template v-else>{{ fmt(entry.info) }}</template>
          </el-descriptions-item>
        </el-descriptions>
      </section>
      <section v-if="scScohItems.length" class="panel wide">
        <div class="panel-title">SC/SCoh 专属指标</div>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item v-for="entry in scScohItems" :key="entry.key" :label="metricLabel(entry.name)">
            <el-tag :type="rawIndicatorView(entry.info).type" size="small">
              {{ rawIndicatorView(entry.info).text }}
            </el-tag>
            <span style="margin-left:4px">理论循环频率={{ fmt(entry.info.theory_cyclic_frequency_hz ?? entry.info.theory_hz) }}Hz</span>
            <span v-if="entry.info.detected_cyclic_frequency_hz != null" style="margin-left:4px">检出={{ fmt(entry.info.detected_cyclic_frequency_hz) }}Hz</span>
            <span v-if="entry.info.carrier_frequency_hz != null" style="margin-left:4px">载频={{ fmt(entry.info.carrier_frequency_hz) }}Hz</span>
            <span style="margin-left:4px">SCoh={{ fmt(entry.info.scoh_peak) }}</span>
            <span style="margin-left:4px">相干峰背景比={{ fmt(entry.info.coherence_background_ratio) }}</span>
            <span style="margin-left:4px">复相关峰背景比={{ fmt(entry.info.sc_background_ratio) }}</span>
          </el-descriptions-item>
        </el-descriptions>
      </section>
    </template>

    <PlanetaryResult v-if="result.is_planetary" class="panel wide" :result="result" />

    <!-- 齿轮方法 -->
    <template v-if="selectedMethodInfo?.category === 'gear' && !result.is_planetary">
      <section class="panel">
        <div class="panel-title">齿轮指标</div>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="SER">{{ fmt(result.ser) }}</el-descriptions-item>
          <el-descriptions-item label="CAR">{{ fmt(result.car) }}</el-descriptions-item>
          <el-descriptions-item v-if="result.fm0" label="FM0">{{ fmt(result.fm0) }}</el-descriptions-item>
          <el-descriptions-item v-if="result.fm4" label="FM4">{{ fmt(result.fm4) }}</el-descriptions-item>
          <el-descriptions-item v-if="result.m6a" label="M6A">{{ fmt(result.m6a) }}</el-descriptions-item>
          <el-descriptions-item v-if="result.m8a" label="M8A">{{ fmt(result.m8a) }}</el-descriptions-item>
          <el-descriptions-item v-if="result.mesh_freq_hz" label="啮合频率">{{ fmt(result.mesh_freq_hz) }} Hz</el-descriptions-item>
          <el-descriptions-item v-if="result.mesh_order" label="啮合阶次">{{ fmt(result.mesh_order) }}</el-descriptions-item>
        </el-descriptions>
      </section>
      <section class="panel">
        <div class="panel-title">齿轮故障指示器</div>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item v-for="(val, name) in result.evaluation?.indicators" :key="name" :label="metricLabel(name)">
            <template v-if="val && typeof val === 'object'">
              <el-tag :type="rawIndicatorView(val).type" size="small">{{ rawIndicatorView(val).text }}</el-tag>
              <span v-if="val.value != null" style="margin-left:4px">值={{ fmt(val.value) }}</span>
            </template>
            <template v-else>{{ fmt(val) }}</template>
          </el-descriptions-item>
        </el-descriptions>
      </section>
    </template>

  </div>
</template>

<script setup>
import { computed } from 'vue'
import PlanetaryResult from './PlanetaryResult.vue'
import CalibrationEvidence from '../CalibrationEvidence.vue'
import CompositeResult from './CompositeResult.vue'
import NeuralPrediction from '../NeuralPrediction.vue'
import { fmt, evaluationStatusType, evaluationStatusText, rawIndicatorView, methodLabel, metricLabel, reasonLabel } from '../../utils/researchDisplay'
import { bearingEvaluationEntries, scScohEntries } from '../../utils/bearingDiagnosis'
const props = defineProps({
  result: { type: Object, required: true },
  selectedMethodInfo: { type: Object, default: null },
})
const bearingEvaluationItems = computed(() => bearingEvaluationEntries(props.result))
const scScohItems = computed(() => scScohEntries(props.result))
</script>

<style scoped>
.result-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
/* 结果面板：统一卡片观感（圆角/边框/阴影走令牌），hover 轻微上浮 */
.panel {
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm);
  padding: 18px 20px;
  min-width: 0;
  transition: transform var(--transition-base), box-shadow var(--transition-base);
}
.panel:hover { transform: translateY(-2px); box-shadow: var(--shadow-md); }
.panel.wide { grid-column: 1 / -1; }
.wide { grid-column: 1 / -1; }
.panel-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
  font-size: 15px;
  color: var(--text-primary);
  margin-bottom: 12px;
}
/* 指标数值等宽数字，读数对齐更稳 */
.panel :deep(.el-descriptions__body) { font-variant-numeric: tabular-nums; }
@media (max-width: 1100px) { .result-grid { grid-template-columns: 1fr; } }
</style>
