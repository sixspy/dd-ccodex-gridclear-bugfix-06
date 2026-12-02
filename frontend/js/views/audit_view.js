export const auditView = `
<section class="view audit" v-if="tab===9">
  <header class="view-head"><h2>操作审计</h2><p class="muted">关闸、出清、封存与结算留痕</p></header>
  <div class="two-window">
    <div class="win">
      <h3>正式留痕（跑次/结算）</h3>
      <ul class="audit-feed">
        <li v-for="a in auditRows.filter(r => r.action !== '争用失败')" :key="a.id">
          <time>{{ a.created_at }}</time>
          <strong>{{ a.actor }}</strong>
          <span>{{ a.action }}</span>
          <code>{{ a.target }}</code>
        </li>
      </ul>
    </div>
    <div class="win contention-win">
      <h3>争用痕（旁窗，禁晋正）</h3>
      <ul class="audit-feed">
        <li v-for="a in contentionRows" :key="a.id">
          <time>{{ a.created_at }}</time>
          <strong>{{ a.actor }}</strong>
          <span>争用失败</span>
          <code>{{ a.target }}</code>
        </li>
        <li v-if="!contentionRows.length" class="muted">暂无争用痕</li>
      </ul>
      <p class="hint">争用败方只留此窗，正式跑次栏永不并入。</p>
    </div>
  </div>
</section>`;