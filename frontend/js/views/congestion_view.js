export const congestionView = `
<section class="view congestion" v-if="tab===3">
  <header class="view-head"><h2>阻塞锁</h2><p class="muted">断面越限处置与入账互锁</p></header>
  <table class="data-table">
    <thead><tr><th>交易日</th><th>时段</th><th>状态</th><th>锁定人</th><th>跑次锁</th><th>操作</th></tr></thead>
    <tbody>
      <tr v-for="row in congestionRows" :key="row.period_id">
        <td>{{ row.trade_date }}</td><td>{{ row.period_code }}</td>
        <td><span :class="row.locked ? 'pill locked' : 'pill open'">{{ row.locked ? '已锁定' : '未锁定' }}</span></td>
        <td>{{ row.locked_by || '—' }}</td>
        <td><span v-if="locksByKey['run:' + row.period_id]" class="pill formal">{{ locksByKey['run:' + row.period_id] }}</span><span v-else class="muted">空闲</span></td>
        <td><button class="btn sm" v-if="canDispatch && !row.locked" @click="lockRow(row.period_id)">锁定</button></td>
      </tr>
    </tbody>
  </table>
  <p class="hint">正式偏差考核须先完成阻塞锁定，否则整笔拒写。</p>
  <div class="win contention-win">
    <h3>争用败方留痕（只留痕，不持锁）</h3>
    <ul class="audit-feed">
      <li v-for="c in contentionRows" :key="c.id">
        <time>{{ c.created_at }}</time><strong>{{ c.actor }}</strong>
        <span>争用失败</span><code>{{ c.target }}</code>
      </li>
      <li v-if="!contentionRows.length" class="muted">暂无争用败方</li>
    </ul>
    <p class="hint">败方假通一律拦在锁页，不落正式跑次。</p>
  </div>
</section>`;