export const settlementLedgerView = `
<section class="view settlement-ledger" v-if="tab===2">
  <header class="view-head"><h2>结算流水</h2><p class="muted">草案、升正与正式入账</p></header>
  <div class="toolbar">
    <select v-model.number="selectedPeriod"><option v-for="p in periods" :key="p.id" :value="p.id">{{p.period_code}}</option></select>
    <button class="btn accent" v-if="canDispatch" @click="doPostFormal">正式结算回写</button>
    <button class="btn" v-if="canDispatch" @click="doPromote">草案升正</button>
  </div>
  <div class="ledger-summary">
    <span>正式条数 {{ formalCount }}</span>
    <span>草案条数 {{ draftCount }}</span>
    <span>作废/痕迹 {{ voidedRows.length }} 条（不计入正式）</span>
    <span>累计电量 {{ totalEnergy }} MWh</span>
  </div>
  <table class="data-table stripe">
    <thead><tr><th>时段</th><th>机组</th><th>电量</th><th>电价</th><th>金额</th><th>性质</th></tr></thead>
    <tbody>
      <tr v-for="row in filteredLedger.filter(r => r.entry_kind !== 'voided')" :key="row.id" :class="row.entry_kind">
        <td>{{ row.period_code }}</td><td>{{ row.unit_code }}</td>
        <td class="num">{{ row.energy_mwh }}</td><td class="num">{{ row.price_yuan_mwh }}</td>
        <td class="num">{{ row.amount_yuan }}</td><td><span class="pill">{{ row.entry_kind }}</span></td>
      </tr>
    </tbody>
  </table>
  <div class="win voided-win">
    <h3>作废/争用痕（旁窗，禁晋正）</h3>
    <table class="data-table compact">
      <thead><tr><th>时段</th><th>机组</th><th>电量</th><th>性质</th><th>误因</th></tr></thead>
      <tbody>
        <tr v-for="row in voidedRows" :key="row.id" class="voided">
          <td>{{ row.period_code }}</td><td>{{ row.unit_code }}</td>
          <td class="num">{{ row.energy_mwh }}</td>
          <td><span class="pill locked">{{ row.entry_kind }}</span></td>
          <td class="muted">仅留档 · 不入正式累计</td>
        </tr>
        <tr v-if="!voidedRows.length"><td colspan="5" class="muted">无作废痕</td></tr>
      </tbody>
    </table>
    <p class="hint">痕表与正式栏分窗：作废痕迹不得晋升正式结算。</p>
  </div>
</section>`;