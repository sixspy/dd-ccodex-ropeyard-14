const ViewCutShip = {
  emits: ["msg"],
  data() {
    return {
      desk: null,
      reels: [],
      form: { order_code: "", reel_id: null, cut_m: 100, dest: "", note: "", mode: "formal" },
    };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        this.desk = (await RopeApi.cutDesk()).data;
        this.reels = (await RopeApi.reels()).items || [];
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async create() {
      try {
        await RopeApi.cutCreate({
          order_code: this.form.order_code,
          reel_id: Number(this.form.reel_id),
          cut_m: Number(this.form.cut_m),
          dest: this.form.dest,
          note: this.form.note,
          mode: this.form.mode,
        });
        this.$emit("msg", "发运单已提交");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async promote(id) {
      try {
        await RopeApi.cutPromote(id);
        this.$emit("msg", "影子发运已升正");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="panel">
      <h2>裁切发运</h2>
      <p style="color:#9aadc2">正式发运须有合格正式检定并立即扣余长；影子单升正时再扣。</p>
      <div class="row">
        <label>单号<input v-model="form.order_code"/></label>
        <label>卷盘
          <select v-model="form.reel_id">
            <option :value="null">选择</option>
            <option v-for="r in reels" :key="r.id" :value="r.id">{{ r.reel_code }} 余{{ r.residual_m }}</option>
          </select>
        </label>
        <label>裁切米<input type="number" v-model.number="form.cut_m"/></label>
        <label>去向<input v-model="form.dest"/></label>
        <label>模式
          <select v-model="form.mode"><option value="formal">正式</option><option value="shadow">影子</option></select>
        </label>
        <button class="btn" @click="create">提交</button>
      </div>
    </div>
    <div class="panel" v-if="desk">
      <h2>正式发运 · 合计 {{ desk.total_cut_m }} 米</h2>
      <table>
        <thead><tr><th>单号</th><th>卷盘</th><th>米</th><th>去向</th></tr></thead>
        <tbody>
          <tr v-for="o in desk.formal" :key="o.id">
            <td>{{ o.order_code }}</td><td>{{ o.reel_id }}</td><td>{{ o.cut_m }}</td><td>{{ o.dest }}</td>
          </tr>
        </tbody>
      </table>
      <h2 style="margin-top:14px">影子发运</h2>
      <table>
        <thead><tr><th>单号</th><th>卷盘</th><th>米</th><th></th></tr></thead>
        <tbody>
          <tr v-for="o in desk.shadow" :key="o.id">
            <td>{{ o.order_code }}</td><td>{{ o.reel_id }}</td><td>{{ o.cut_m }}</td>
            <td><button class="btn secondary" @click="promote(o.id)">升正</button></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
};
