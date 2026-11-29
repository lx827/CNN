<template>
  <section v-if="result?.record_calibration" class="record-calibration">
    <div class="title">
      批次齿轮跨测点校准
      <el-tag :type="gearView.tagType" size="small">{{ gearView.label }}</el-tag>
    </div>
    <p>方案：{{ result.record_calibration.profile }}。下列固定规则按 OR 组合：任一规则阳性即触发批次齿轮异常；全部规则可评估且均阴性时，才给出阴性结论。</p>
    <p>这是本批次多个测点的判断依据。各测点的独立诊断保留在对应通道明细中。</p>
    <el-table :data="result.record_calibration.rules" border size="small">
      <el-table-column label="来源测点" width="100"><template #default="{ row }">CH{{ row.channel }}</template></el-table-column>
      <el-table-column prop="method" label="来源方法" min-width="110" />
      <el-table-column label="冻结规则" min-width="240">
        <template #default="{ row }">{{ row.metric }}.{{ row.field }} {{ row.direction === 'above' ? '>' : '<' }} {{ fmt(row.threshold) }}</template>
      </el-table-column>
      <el-table-column label="本批次读数" min-width="110"><template #default="{ row }">{{ fmt(row.value) }}</template></el-table-column>
      <el-table-column label="规则评估" width="110">
        <template #default="{ row }"><el-tag :type="rawIndicatorView(row).type" size="small">{{ rawIndicatorView(row).text }}</el-tag></template>
      </el-table-column>
    </el-table>
  </section>
</template>

<script setup>
import { computed } from 'vue'
import { fmt, rawIndicatorView } from '../utils/researchDisplay'
import { getDiagnosisView } from '../utils/diagnosisStatus'
const props = defineProps({ result: { type: Object, default: null } })
const gearView = computed(() => {
  const calibration = props.result?.record_calibration
  if (!calibration) return getDiagnosisView(null)
  const objectIds = calibration.object_ids || calibration.rules.map(rule => `ch${rule.channel}/gear`)
  const evaluations = objectIds.map(objectId => props.result.evaluations.find(item => item.object_id === objectId))
  const valid = evaluations.filter(item => item?.evaluation_status === 'evaluated')
  const positive = valid.find(item => item.diagnosis_conclusion === 'fault')
    || valid.find(item => item.diagnosis_conclusion === 'warning')
  const allNormal = valid.length === objectIds.length && valid.every(item => item.diagnosis_conclusion === 'normal')
  return getDiagnosisView({
    object_id: 'record_gear_display',
    evaluation_status: positive || allNormal ? 'evaluated' : 'indeterminate',
    diagnosis_conclusion: positive?.diagnosis_conclusion || (allNormal ? 'normal' : 'unknown'),
  })
})
</script>

<style scoped>
.record-calibration { padding: 16px; margin: 12px 0; border: 1px solid var(--border-light); border-radius: var(--radius-md); }
.title { display: flex; gap: 8px; align-items: center; font-weight: 600; }
p { color: var(--text-secondary); font-size: 13px; margin: 8px 0; }
</style>
