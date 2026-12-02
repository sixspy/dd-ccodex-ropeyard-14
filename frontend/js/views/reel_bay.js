const ViewReelBay = {
  emits: ["msg"],
  data() {
    return {
      items: [],
      inv: null,
      bays: [],
      form: { reel_code: "", run_id: null, length_m: 1000, diameter_mm: 16, require_closed: true },
      bayForm: { reel_id: null, bay_code: "" },
      runs: [],
    };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        const r = await RopeApi.reels();
        this.items = r.items || [];
        this.inv = r.inventory;
        this.bays = (await RopeApi.bays()).items || [];
        this.runs = (await RopeApi.twistRuns()).items || [];
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async create() {
      try {
        await RopeApi.createReel({
          reel_code: this.form.reel_code,
          run_id: Number(this.form.run_id),
          length_m: Number(this.form.length_m),
          diameter_mm: Number(this.form.diameter_mm),
          require_closed: !!this.form.require_closed,
        });
        this.$emit("msg", "卷盘已建");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async assign() {
      try {
        await RopeApi.assignBay(Number(this.bayForm.reel_id), this.bayForm.bay_code);
        this.$emit("msg", "已入架");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="panel" v-if="inv">
      <h2>卷盘仓</h2>
      <div class="grid">
        <div class="stat"><div class="k">卷数</div><div class="v">{{ inv.count }}</div></div>
        <div class="stat"><div class="k">余长合计</div><div class="v">{{ inv.total_residual_m }}</div></div>
      </div>
      <div class="row" style="margin-top:10px">
        <label>卷盘号<input v-model="form.reel_code"/></label>
        <label>机次
          <select v-model="form.run_id">
            <option :value="null">选择</option>
            <option v-for="r in runs" :key="r.id" :value="r.id">{{ r.run_code }}{{ r.closed?'·已结':'·未结' }}</option>
          </select>
        </label>
        <label>长度米<input type="number" v-model.number="form.length_m"/></label>
        <label>直径mm<input type="number" v-model.number="form.diameter_mm"/></label>
        <label>须结批<select v-model="form.require_closed"><option :value="true">是</option><option :value="false">否</option></select></label>
        <button class="btn" @click="create">建卷</button>
      </div>
      <table>
        <thead><tr><th>卷盘</th><th>机次</th><th>长度</th><th>余长</th><th>状态</th><th>货位</th></tr></thead>
        <tbody>
          <tr v-for="r in items" :key="r.id">
            <td>{{ r.reel_code }}</td><td>{{ r.run_id }}</td><td>{{ r.length_m }}</td>
            <td>{{ r.residual_m }}</td><td>{{ r.status }}</td><td>{{ r.rack_bay }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel">
      <h2>入线架</h2>
      <div class="row">
        <label>卷盘
          <select v-model="bayForm.reel_id">
            <option :value="null">选择</option>
            <option v-for="r in items" :key="r.id" :value="r.id">{{ r.reel_code }}</option>
          </select>
        </label>
        <label>货位
          <select v-model="bayForm.bay_code">
            <option value="">选择</option>
            <option v-for="b in bays" :key="b.id" :value="b.bay_code">{{ b.bay_code }} {{ b.occupied }}/{{ b.capacity }}</option>
          </select>
        </label>
        <button class="btn" @click="assign">入架</button>
      </div>
    </div>
  </div>`,
};
