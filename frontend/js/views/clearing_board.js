export const clearingBoardView = `
<section class="view clearing-board" v-if="tab===0">
  <header class="view-head"><h2>出清看板</h2><p class="muted">边际电价、叠供阶梯与演算痕迹</p></header>
  <div class="toolbar">
    <select v-model.number="selectedPeriod" @change="loadPeriodBoard">
      <option v-for="p in periods" :key="p.id" :value="p.id">{{ p.trade_date }} {{ p.period_code }}</option>
    </select>
    <button class="btn accent" v-if="canDispatch" @click="doCloseGate">关申报闸</button>
    <button class="btn" v-if="canDispatch" @click="doFormalRun">正式出清</button>
    <button class="btn ghost" v-if="canDispatch" @click="doTrialRun">试算出清</button>
    <button class="btn" v-if="canDispatch" @click="doSealLatest">封存最近快照</button>
  </div>
  <div class="kpi-grid" v-if="board">
    <motion-card v-for="k in boardKpis" :key="k.label" :label="k.label" :value="k.value"/>
  </div>
  <svg class="merit-svg" viewBox="0 0 480 200" v-if="meritPolyline">
    <polyline :points="meritPolyline" fill="none" stroke="#48f2b5" stroke-width="2"/>
  </svg>
  <div class="two-window">
    <div class="win formal-run-win">
      <h3>跑次正式栏</h3>
      <table class="data-table"><thead><tr><th>时间</th><th>模式</th><th>边际价</th><th>出清量</th><th>跑次人</th></tr></thead>
        <tbody><tr v-for="r in formalRunRows" :key="r.id"><td>{{r.created_at}}</td><td><span class="pill formal">{{r.run_mode}}</span></td><td class="num">{{r.marginal_price}}</td><td class="num">{{r.total_cleared_mwh}}</td><td>{{r.runner}}</td></tr></tbody>
      </table>
      <p class="hint">正式跑次栏只收胜方落册行；争用败方永不入册。</p>
    </div>
    <div class="win contention-win">
      <h3>争用痕（旁窗）</h3>
      <ul class="audit-feed">
        <li v-for="c in selectedContention" :key="c.id">
          <time>{{ c.created_at }}</time><strong>{{ c.actor }}</strong>
          <span>争用失败</span><code>{{ c.target }}</code>
        </li>
        <li v-if="!selectedContention.length" class="muted">本时段暂无争用痕</li>
      </ul>
      <p class="hint">争用痕仅供审计，不得晋升正式跑次。</p>
    </div>
  </div>
</section>`;