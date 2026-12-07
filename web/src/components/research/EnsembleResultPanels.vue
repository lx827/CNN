<template>
  <div class="grid">
    <section v-for="evaluation in result.evaluations || []" :key="evaluation.object_id" class="panel">
      <div class="panel-title">{{ evaluation.object_id }} · 对象证据评估</div>
      <el-tag :type="evaluationStatusType(evaluation.evaluation_status)">{{ evaluationStatusText(evaluation.evaluation_status) }}</el-tag>
      <span> · 对象结论 {{ evaluation.diagnosis_conclusion }}</span>
      <p v-if="evaluation.reason">{{ evaluation.reason }}</p>
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item label="正常证据质量">{{ percent(evaluation.fusion?.normal_mass) }}</el-descriptions-item>
        <el-descriptions-item label="异常证据质量">{{ percent(evaluation.fusion?.anomaly_mass) }}</el-descriptions-item>
        <el-descriptions-item label="未知质量">{{ percent(evaluation.fusion?.ignorance_mass) }}</el-descriptions-item>
        <el-descriptions-item label="冲突">{{ fmt(evaluation.fusion?.conflict) }}</el-descriptions-item>
      </el-descriptions>
      <h4>依赖分组</h4>
      <p v-if="!evaluation.fusion?.groups?.length">没有可融合的有效证据。</p>
      <ul v-else>
        <li v-for="(group, index) in evaluation.fusion.groups" :key="index">{{ group.evidence_ids.join(' / ') }} · {{ group.dependencies.join(' / ') }}</li>
      </ul>
      <p class="hint">共享原始信号、分解或包络后端的证据按依赖关系分组，不按方法数量重复投票。</p>
    </section>

    <section class="panel">
      <div class="panel-title">时域原始指标</div>
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item label="RMS">{{ fmt(result.time_features?.rms) }}</el-descriptions-item>
        <el-descriptions-item label="峭度">{{ fmt(result.time_features?.kurtosis) }}</el-descriptions-item>
        <el-descriptions-item label="峰值因子">{{ fmt(result.time_features?.crest_factor) }}</el-descriptions-item>
        <el-descriptions-item label="RMS MAD-Z">{{ fmt(result.time_features?.rms_mad_z) }}</el-descriptions-item>
      </el-descriptions>
      <p class="hint">原始统计读数本身不构成额外独立投票。</p>
    </section>

    <section class="panel wide">
      <div class="panel-title">各方法对象结论</div>
      <p v-if="methodRows.length === 0">暂无方法评估结果。</p>
      <div v-for="row in methodRows" :key="row.key" class="method-row">
        <strong>{{ row.method }}</strong>
        <el-tag :type="row.view.tagType" size="small">{{ row.view.text }}</el-tag>
        <span>健康度 {{ row.view.scoreText }}</span>
        <span class="hint">{{ row.reason || '—' }}</span>
        <details v-if="row.rules.length" class="rule-details">
          <summary>查看判定依据（{{ row.rules.length }} 条）</summary>
          <p v-for="(rule, index) in row.rules" :key="index">
            {{ rule.metric }}.{{ rule.field }}：当前 {{ fmt(rule.value) }}；阈值 {{ rule.direction === 'above' ? '>' : '<' }} {{ fmt(rule.threshold) }}；
            {{ rule.evaluable === false ? '不可评估' : rule.warning ? '触发' : '未触发' }}
          </p>
        </details>
      </div>
    </section>

    <section v-for="(gear, key) in planetaryResults" :key="key" class="panel wide">
      <PlanetaryResult :result="gear" />
    </section>
    <section class="panel wide" v-if="result.recommendation">
      <div class="panel-title">诊断建议</div><p>{{ result.recommendation }}</p>
    </section>
  </div>
</template>
<script setup>
import { computed } from 'vue'
import PlanetaryResult from './PlanetaryResult.vue'
import { fmt, percent, evaluationStatusType, evaluationStatusText } from '../../utils/researchDisplay'
import { getDiagnosisView } from '../../utils/diagnosisStatus'
import { bearingReasonText } from '../../utils/bearingDiagnosis'
const props = defineProps({ result: { type: Object, required: true } })
const methodRows = computed(() => ['bearing_results', 'gear_results'].flatMap(kind =>
  Object.entries(props.result[kind] || {}).map(([method, local]) => ({
    key: `${kind}:${method}`, method, view: getDiagnosisView(local),
    reason: local?.error || (local?.reason || local?.fallback_reason ? bearingReasonText(local.reason || local.fallback_reason) : ''),
    rules: Object.values(local?.evaluation?.indicators || {}).flatMap(indicator =>
      indicator?.rule_evaluations || (indicator?.threshold != null && indicator?.metric ? [indicator] : [])),
  }))))
const planetaryResults = computed(() => Object.fromEntries(Object.entries(props.result.gear_results || {}).filter(([, local]) => local?.is_planetary)))
</script>
<style scoped>
.grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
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
.wide { grid-column: 1 / -1; }
.panel-title { font-weight: 600; font-size: 15px; color: var(--text-primary); margin-bottom: 12px; }
h4 { font-size: 13px; font-weight: 600; color: var(--text-primary); margin: 14px 0 6px; }
.hint { color: var(--text-secondary); line-height: 1.6; }
/* 方法结论行：浅底分条，便于逐行扫读 */
.method-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 8px 0;
  padding: 10px 12px;
  background: var(--bg-subtle);
  border-radius: var(--radius-md);
}
.method-row strong { color: var(--text-primary); }
.rule-details { flex-basis: 100%; font-size: 13px; }
.rule-details p { margin: 6px 0; }
.panel :deep(.el-descriptions__body) { font-variant-numeric: tabular-nums; }
@media (max-width: 1100px) { .grid { grid-template-columns: 1fr; } }
</style>
