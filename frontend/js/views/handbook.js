const ViewHandbook = {
  emits: ["msg"],
  data() {
    return {
      ref: null,
      tips: null,
      schedule: null,
      machines: [],
      form: { shift_code: "", crew: "", machine_code: "TW-01", starts_at: "", ends_at: "" },
    };
  },
  async mounted() {
    try {
      this.ref = (await RopeApi.reference()).data;
      this.tips = (await RopeApi.tips()).data;
      await this.reload();
      const m = await RopeApi.machines();
      this.machines = m.items || [];
      if (this.machines.length) this.form.machine_code = this.machines[0].machine_code;
    } catch (e) {
      this.$emit("msg", e.message);
    }
  },
  methods: {
    async reload() {
      this.schedule = (await RopeApi.schedule()).data;
    },
    overlapCodes() {
      return new Set((this.schedule?.overlaps || []).map((o) => o.machine_code));
    },
    async createShift() {
      try {
        await RopeApi.scheduleCreate({
          shift_code: this.form.shift_code,
          crew: this.form.crew,
          machine_code: this.form.machine_code,
          starts_at: this.form.starts_at,
          ends_at: this.form.ends_at,
        });
        this.$emit("msg", "班次已排");
        this.form.shift_code = "";
        this.form.crew = "";
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="panel" v-if="ref">
      <h2>工艺步骤</h2>
      <table>
        <thead><tr><th>步</th><th>名称</th><th>说明</th></tr></thead>
        <tbody>
          <tr v-for="s in ref.process_steps" :key="s.step">
            <td>{{ s.step }}</td><td>{{ s.name }}</td><td>{{ s.desc }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel" v-if="ref">
      <h2>直径破断参考</h2>
      <table>
        <thead><tr><th>直径</th><th>锦纶</th><th>涤纶</th><th>丙纶</th><th>高强</th></tr></thead>
        <tbody>
          <tr v-for="r in ref.diameter_break_table" :key="r.diameter_mm">
            <td>{{ r.diameter_mm }}</td><td>{{ r.pa6_kn }}</td><td>{{ r.pet_kn }}</td><td>{{ r.pp_kn }}</td><td>{{ r.hmpe_kn }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel" v-if="tips">
      <h2>机台提示</h2>
      <ul><li v-for="(t,i) in tips.machine_hints" :key="i">{{ t }}</li></ul>
      <h2>检定提示</h2>
      <ul><li v-for="(t,i) in tips.proof_hints" :key="i">{{ t }}</li></ul>
    </div>
    <div class="panel" v-if="schedule">
      <h2>班次排班</h2>
      <p style="color:#9aadc2">同机台班次时间重叠时，捻绳机次写口硬拒第二笔正式机次（甲路，同事务回滚）。</p>
      <div v-if="schedule.overlaps && schedule.overlaps.length" class="row" style="margin:8px 0">
        <span v-for="o in schedule.overlaps" :key="o.machine_code" class="tag bad">
          {{ o.machine_code }} 班次重叠 · 禁开第二正式机次（{{ o.shift_codes.join('/') }}）
        </span>
      </div>
      <div class="row">
        <label>班次号<input v-model="form.shift_code" placeholder="S-D"/></label>
        <label>班组<input v-model="form.crew" placeholder="甲班"/></label>
        <label>机台
          <select v-model="form.machine_code">
            <option v-for="m in machines" :key="m.id" :value="m.machine_code">{{ m.machine_code }}</option>
          </select>
        </label>
        <label>起<input v-model="form.starts_at" placeholder="2026-12-03T08:00:00Z"/></label>
        <label>止<input v-model="form.ends_at" placeholder="2026-12-03T16:00:00Z"/></label>
        <button class="btn" @click="createShift">排班次</button>
      </div>
      <table>
        <thead><tr><th>班次</th><th>班组</th><th>机台</th><th>起</th><th>止</th><th>闸口</th></tr></thead>
        <tbody>
          <tr v-for="s in schedule.shifts" :key="s.id">
            <td>{{ s.shift_code }}</td><td>{{ s.crew }}</td><td>{{ s.machine_code }}</td>
            <td>{{ s.starts_at }}</td><td>{{ s.ends_at }}</td>
            <td>
              <span v-if="s.overlap" class="tag bad">重叠 · 禁第二正式机次</span>
              <span v-else class="tag ok">正常</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
};
