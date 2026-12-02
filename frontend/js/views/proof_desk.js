const ViewProofDesk = {
  emits: ["msg"],
  data() {
    return {
      desk: null,
      reels: [],
      form: { test_code: "", reel_id: null, break_kn: 40, elongation_pct: 12, mode: "formal" },
    };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        this.desk = (await RopeApi.proofDesk()).data;
        this.reels = (await RopeApi.reels()).items || [];
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async create() {
      try {
        await RopeApi.proofCreate({
          test_code: this.form.test_code,
          reel_id: Number(this.form.reel_id),
          break_kn: Number(this.form.break_kn),
          elongation_pct: Number(this.form.elongation_pct),
          mode: this.form.mode,
        });
        this.$emit("msg", "检定已提交");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async promote(id) {
      try {
        await RopeApi.proofPromote(id);
        this.$emit("msg", "影子已升正");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="panel">
      <h2>破断检台</h2>
      <p style="color:#9aadc2">正式路径须机次已结批；影子路径可先落草案，升正时再校验结批。</p>
      <div class="row">
        <label>检定号<input v-model="form.test_code"/></label>
        <label>卷盘
          <select v-model="form.reel_id">
            <option :value="null">选择</option>
            <option v-for="r in reels" :key="r.id" :value="r.id">{{ r.reel_code }} / 机次{{ r.run_id }}</option>
          </select>
        </label>
        <label>破断kN<input type="number" step="0.1" v-model.number="form.break_kn"/></label>
        <label>伸长%<input type="number" step="0.1" v-model.number="form.elongation_pct"/></label>
        <label>模式
          <select v-model="form.mode"><option value="formal">正式</option><option value="shadow">影子</option></select>
        </label>
        <button class="btn" @click="create">提交</button>
      </div>
    </div>
    <div class="panel" v-if="desk">
      <h2>正式检定</h2>
      <table>
        <thead><tr><th>号</th><th>卷盘</th><th>破断</th><th>伸长</th><th>等级</th></tr></thead>
        <tbody>
          <tr v-for="t in desk.formal" :key="t.id">
            <td>{{ t.test_code }}</td><td>{{ t.reel_id }}</td><td>{{ t.break_kn }}</td>
            <td>{{ t.elongation_pct }}</td>
            <td><span class="tag" :class="t.grade==='不合格'?'bad':'ok'">{{ t.grade }}</span></td>
          </tr>
        </tbody>
      </table>
      <h2 style="margin-top:14px">影子草案</h2>
      <table>
        <thead><tr><th>号</th><th>卷盘</th><th>等级</th><th></th></tr></thead>
        <tbody>
          <tr v-for="t in desk.shadow" :key="t.id">
            <td>{{ t.test_code }}</td><td>{{ t.reel_id }}</td>
            <td><span class="tag shadow">{{ t.grade }}</span></td>
            <td><button class="btn secondary" @click="promote(t.id)">升正</button></td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
};
