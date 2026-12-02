const ViewHandbook = {
  emits: ["msg"],
  data() {
    return { ref: null, tips: null, schedule: null };
  },
  async mounted() {
    try {
      this.ref = (await RopeApi.reference()).data;
      this.tips = (await RopeApi.tips()).data;
      this.schedule = (await RopeApi.schedule()).data;
    } catch (e) {
      this.$emit("msg", e.message);
    }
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
      <h2>班次</h2>
      <table>
        <thead><tr><th>班次</th><th>班组</th><th>机台</th><th>起</th><th>止</th></tr></thead>
        <tbody>
          <tr v-for="s in schedule.shifts" :key="s.id">
            <td>{{ s.shift_code }}</td><td>{{ s.crew }}</td><td>{{ s.machine_code }}</td>
            <td>{{ s.starts_at }}</td><td>{{ s.ends_at }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
};
