const ViewAuditLog = {
  emits: ["msg"],
  data() {
    return { items: [] };
  },
  async mounted() {
    try {
      this.items = (await RopeApi.audit()).items || [];
    } catch (e) {
      this.$emit("msg", e.message);
    }
  },
  template: `
  <div class="panel">
    <h2>操作审计</h2>
    <table>
      <thead><tr><th>时间</th><th>操作者</th><th>动作</th><th>对象</th><th>详情</th></tr></thead>
      <tbody>
        <tr v-for="a in items" :key="a.id">
          <td>{{ a.at }}</td><td>{{ a.actor }}</td><td>{{ a.action }}</td><td>{{ a.entity }}</td><td>{{ a.detail }}</td>
        </tr>
      </tbody>
    </table>
  </div>`,
};
