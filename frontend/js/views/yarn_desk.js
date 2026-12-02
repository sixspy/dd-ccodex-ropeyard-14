const ViewYarnDesk = {
  emits: ["msg"],
  data() {
    return {
      lots: [],
      spools: [],
      form: { lot_code: "", fiber: "PA6", denier: 1000, note: "" },
      spoolForm: { lot_id: null, spool_code: "", residual_m: 1000, rack_bay: "" },
    };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        const r = await RopeApi.yarnLots();
        this.lots = r.items || [];
        const s = await RopeApi.spools();
        this.spools = s.items || [];
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async createLot() {
      try {
        await RopeApi.yarnCreate(this.form);
        this.$emit("msg", "已建批");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async lockLot(id) {
      try {
        await RopeApi.yarnLock(id);
        this.$emit("msg", "配组已锁定");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async addSpool() {
      try {
        await RopeApi.spoolAdd({
          ...this.spoolForm,
          lot_id: Number(this.spoolForm.lot_id),
          residual_m: Number(this.spoolForm.residual_m),
        });
        this.$emit("msg", "纱锭已加入");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="panel">
      <h2>纱锭配组</h2>
      <div class="row">
        <label>批号<input v-model="form.lot_code"/></label>
        <label>纤维<select v-model="form.fiber"><option>PA6</option><option>PET</option><option>PP</option><option>HMPE</option><option>ARAMID</option></select></label>
        <label>纤度<input type="number" v-model.number="form.denier"/></label>
        <label>备注<input v-model="form.note"/></label>
        <button class="btn" @click="createLot">新建批</button>
      </div>
      <table>
        <thead><tr><th>批号</th><th>纤维</th><th>纤度</th><th>锁定</th><th>锭数</th><th>余长</th><th></th></tr></thead>
        <tbody>
          <tr v-for="l in lots" :key="l.id">
            <td>{{ l.lot_code }}</td><td>{{ l.fiber }}</td><td>{{ l.denier }}</td>
            <td><span class="tag" :class="l.locked?'ok':''">{{ l.locked?'已锁':'未锁' }}</span></td>
            <td>{{ l.spool_count }}</td><td>{{ l.total_residual_m }}</td>
            <td><button class="btn secondary" v-if="!l.locked" @click="lockLot(l.id)">锁定</button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel">
      <h2>加纱锭</h2>
      <div class="row">
        <label>批
          <select v-model="spoolForm.lot_id">
            <option :value="null">选择</option>
            <option v-for="l in lots" :key="l.id" :value="l.id">{{ l.lot_code }}</option>
          </select>
        </label>
        <label>锭号<input v-model="spoolForm.spool_code"/></label>
        <label>余长米<input type="number" v-model.number="spoolForm.residual_m"/></label>
        <label>货位<input v-model="spoolForm.rack_bay"/></label>
        <button class="btn" @click="addSpool">加入</button>
      </div>
      <table>
        <thead><tr><th>锭号</th><th>批</th><th>余长</th><th>状态</th><th>货位</th></tr></thead>
        <tbody>
          <tr v-for="s in spools" :key="s.id">
            <td>{{ s.spool_code }}</td><td>{{ s.lot_id }}</td><td>{{ s.residual_m }}</td><td>{{ s.status }}</td><td>{{ s.rack_bay }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
};
