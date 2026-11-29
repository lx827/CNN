<template>
  <div v-if="result?.calibration" class="calibration-evidence">
    <p>现场校准：{{ result.calibration.profile }}。下列主规则任一成立时触发校准异常。</p>
    <el-descriptions :column="1" border size="small">
      <el-descriptions-item v-for="(rule, index) in primaryRules" :key="index" :label="`主规则 ${index + 1}`">
        {{ rule.metric }}.{{ rule.field }} {{ rule.direction === 'above' ? '>' : '<' }} {{ fmt(rule.threshold) }}；
        当前值 {{ fmt(result.calibration.original_indicators[rule.metric]?.[rule.field]) }}
      </el-descriptions-item>
      <el-descriptions-item v-for="(rule, target) in result.calibration.target_rules" :key="target" :label="`目标证据 ${target}`">
        {{ rule.metric }}.{{ rule.field }} {{ rule.direction === 'above' ? '>' : '<' }} {{ fmt(rule.threshold) }}；
        当前值 {{ fmt(result.calibration.original_indicators[rule.metric]?.[rule.field]) }}
        <el-tag :type="rawIndicatorView(result.evaluation?.indicators?.[target]).type" size="small">
          {{ rawIndicatorView(result.evaluation?.indicators?.[target]).text }}
        </el-tag>
      </el-descriptions-item>
    </el-descriptions>
    <el-collapse>
      <el-collapse-item title="校准前指标（仅供对照，不参与当前结论）" name="original">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item v-for="(indicator, name) in result.calibration.original_indicators" :key="name" :label="name">
            <el-tag :type="rawIndicatorView(indicator).type" size="small">{{ rawIndicatorView(indicator).text }}</el-tag>
            <span> {{ fmt(indicator.value ?? indicator.snr) }}</span>
          </el-descriptions-item>
        </el-descriptions>
      </el-collapse-item>
    </el-collapse>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { fmt, rawIndicatorView } from '../utils/researchDisplay'
const props = defineProps({ result: { type: Object, default: null } })
const primaryRules = computed(() => props.result?.calibration
  ? [props.result.calibration, ...(props.result.calibration.additional_rules || [])] : [])
</script>

<style scoped>
.calibration-evidence { margin: 8px 0; }
p { color: var(--text-secondary); font-size: 13px; }
</style>
