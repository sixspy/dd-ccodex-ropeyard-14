const ViewTwistBoard = {
  emits: ["msg"],
  data() {
    return {
      board: null,
      lots: [],
      spools: [],
      form: { run_code: "", machine_id: 1, lot_id: null, target_tpi: 12, spool_ids: "", note: "" },
      readForm: { run_id: null, tpi_value: 12, tension_n: 120 },
      detail: null,
    };
  },
  async mounted() {
    await this.reload();
  },
  computed: {
    guardMap() {
      const m = {};
      (this.board?.shift_guards || []).forEach((g) => {
        m[g.machine_code] = g;
      });
      return m;
    },
    selectedMachineCode() {
      const hit = (this.board?.machines || []).find((x) => x.id === Number(this.form.machine_id));
      return hit ? hit.machine_code : "";
    },
    selectedGuard() {
      return this.guardMap[this.selectedMachineCode] || null;
    },
  },
  methods: {
    async reload() {
      try {
        this.board = (await RopeApi.twistBoard()).data;
        this.lots = (await RopeApi.yarnLots()).items || [];
        this.spools = (await RopeApi.spools()).items || [];
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async openRun() {
      try {
        const spool_ids = String(this.form.spool_ids)
          .split(",")
          .map((x) => Number(x.trim()))
          .filter(Boolean);
        await RopeApi.openRun({
          run_code: this.form.run_code,
          machine_id: Number(this.form.machine_id),
          lot_id: Number(this.form.lot_id),
          target_tpi: Number(this.form.target_tpi),
          spool_ids,
          note: this.form.note,
        });
        this.$emit("msg", "机次已开");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async addReading() {
      try {
        await RopeApi.addReading(Number(this.readForm.run_id), {
          tpi_value: Number(this.readForm.tpi_value),
          tension_n: Number(this.readForm.tension_n),
        });
        this.$emit("msg", "读数已记");
        await this.showDetail(Number(this.readForm.run_id));
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async closeRun(id) {
      try {
        await RopeApi.closeRun(id);
        this.$emit("msg", "机次已结批");
        await this.reload();
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
    async showDetail(id) {
      try {
        this.detail = (await RopeApi.twistDetail(id)).data;
        this.readForm.run_id = id;
      } catch (e) {
        this.$emit("msg", e.message);
      }
    },
  },
  template: `
  <div>
    <div class="panel" v-if="board">
      <h2>捻绳机次</h2>
      <div class="grid">
        <div class="stat"><div class="k">运转中</div><div class="v">{{ board.open_runs }}</div></div>
        <div class="stat"><div class="k">已结批</div><div class="v">{{ board.closed_runs }}</div></div>
      </div>

      <h2 style="margin-top:14px">机台班次窗（同屏核对）</h2>
      <table>
        <thead><tr><th>机台</th><th>当前活跃班次窗</th><th>重叠闸口</th></tr></thead>
        <tbody>
          <tr v-for="g in board.shift_guards" :key="g.machine_code">
            <td>{{ g.machine_code }}</td>
            <td>
              <span v-if="!g.windows.length" style="color:#9aadc2">无在班班次</span>
              <span v-for="w in g.windows" :key="w.shift_code" style="margin-right:10px">
                {{ w.shift_code }}（{{ w.starts_at }} ~ {{ w.ends_at }}）
              </span>
            </td>
            <td>
              <span v-if="g.blocked" class="tag bad">重叠 · 禁开第二正式机次</span>
              <span v-else class="tag ok">可开跑</span>
            </td>
          </tr>
        </tbody>
      </table>

      <div class="row" style="margin-top:10px">
        <label>机次号<input v-model="form.run_code"/></label>
        <label>设备
          <select v-model.number="form.machine_id">
            <option v-for="m in board.machines" :key="m.id" :value="m.id">{{ m.machine_code }}</option>
          </select>
        </label>
        <label>纱锭批
          <select v-model="form.lot_id">
            <option :value="null">选择</option>
            <option v-for="l in lots" :key="l.id" :value="l.id">{{ l.lot_code }}{{ l.locked?'':'（未锁）' }}</option>
          </select>
        </label>
        <label>目标捻度<input type="number" step="0.1" v-model.number="form.target_tpi"/></label>
        <label>纱锭ID逗号分隔<input v-model="form.spool_ids" placeholder="1,2"/></label>
        <button class="btn" :disabled="selectedGuard && selectedGuard.blocked" @click="openRun">开机次</button>
      </div>
      <div v-if="selectedGuard && selectedGuard.blocked" class="row" style="margin-top:6px">
        <span class="tag bad">
          {{ selectedMachineCode }} 班次窗重叠（{{ selectedGuard.shift_codes.join('/') }}），
          重叠窗内已有正式机次时第二笔将拒写并回滚
        </span>
      </div>

      <table>
        <thead><tr><th>机次</th><th>设备</th><th>批</th><th>目标捻</th><th>状态</th><th></th></tr></thead>
        <tbody>
          <tr v-for="r in board.recent" :key="r.id">
            <td>{{ r.run_code }}</td><td>{{ r.machine_id }}</td><td>{{ r.lot_id }}</td>
            <td>{{ r.target_tpi }}</td><td>{{ r.status }}</td>
            <td>
              <button class="btn secondary" @click="showDetail(r.id)">详情</button>
              <button class="btn warn" v-if="!r.closed" @click="closeRun(r.id)">结批</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel" v-if="detail">
      <h2>机次详情 · 均捻 {{ detail.avg_tpi }}</h2>
      <div class="row">
        <label>机次ID<input v-model.number="readForm.run_id"/></label>
        <label>捻度<input type="number" step="0.1" v-model.number="readForm.tpi_value"/></label>
        <label>张力N<input type="number" v-model.number="readForm.tension_n"/></label>
        <button class="btn" @click="addReading">记读数</button>
      </div>
      <table>
        <thead><tr><th>序</th><th>捻度</th><th>张力</th><th>来源</th><th>时间</th></tr></thead>
        <tbody>
          <tr v-for="x in detail.readings" :key="x.id">
            <td>{{ x.seq }}</td><td>{{ x.tpi_value }}</td><td>{{ x.tension_n }}</td><td>{{ x.source }}</td><td>{{ x.captured_at }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>`,
};
