<template>
  <section v-if="result" class="neural-result">
    <h4>神经网络故障识别</h4>
    <template v-if="result.evaluation_status === 'evaluated'">
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item label="识别类型">
          <el-tag :type="result.class_id === 0 ? 'success' : 'warning'">{{ result.prediction_zh }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="余弦相似度">{{ result.cosine_score.toFixed(4) }}</el-descriptions-item>
        <el-descriptions-item label="分析窗口">{{ result.window_count }}</el-descriptions-item>
        <el-descriptions-item label="模型">O9 · 第 {{ result.training_epoch }} 轮 EMA</el-descriptions-item>
      </el-descriptions>
      <el-table :data="result.ranking.slice(0, 3)" size="small">
        <el-table-column prop="label" label="候选故障" />
        <el-table-column label="余弦相似度">
          <template #default="{ row }">{{ row.score.toFixed(4) }}</template>
        </el-table-column>
      </el-table>
      <p>分数表示与故障原型的相似程度。传统诊断证据和健康度在上方展示。</p>
    </template>
    <el-text v-else type="info">信号长度不足一个模型窗口，请选择更长的分析区间。</el-text>
  </section>
</template>

<script setup>
defineProps({ result: { type: Object, default: null } })
</script>

<style scoped>
.neural-result { margin: 16px 0; }
h4 { margin: 0 0 12px; }
p { font-size: 12px; color: var(--text-secondary); }
</style>
