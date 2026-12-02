const ViewStubsBridge = {
  emits: ["msg"],
  data() {
    return { data: null };
  },
  async mounted() {
    await this.reload();
  },
  methods: {
    async reload() {
      try {
        this.data = await RopeApi.stubs();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async setTorque(on) {
      try {
        await RopeApi.setTorque({ connected: on, note: on ? "演示接通" : "断开" });
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async setDens(on) {
      try {
        await RopeApi.setDens({ connected: on, note: on ? "演示接通" : "断开" });
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div class="panel" v-if="data">
    <h2>空桩桥</h2>
    <p style="color:#9aadc2">外置扭矩仪与线密度仪未接通时禁止用缓存顶替实测。</p>
    <div class="grid">
      <div class="stat">
        <div class="k">扭矩仪</div>
        <div class="v">{{ data.torque.connected ? '已接' : '未接' }}</div>
        <div class="row" style="margin-top:8px">
          <button class="btn" @click="setTorque(true)">接通</button>
          <button class="btn secondary" @click="setTorque(false)">断开</button>
        </div>
      </div>
      <div class="stat">
        <div class="k">线密度仪</div>
        <div class="v">{{ data.dens.connected ? '已接' : '未接' }}</div>
        <div class="row" style="margin-top:8px">
          <button class="btn" @click="setDens(true)">接通</button>
          <button class="btn secondary" @click="setDens(false)">断开</button>
        </div>
      </div>
    </div>
    <table style="margin-top:12px">
      <thead><tr><th>桥</th><th>规则</th></tr></thead>
      <tbody>
        <tr v-for="h in data.handbooks" :key="h.name"><td>{{ h.name }}</td><td>{{ h.rule }}</td></tr>
      </tbody>
    </table>
  </div>`,
};
