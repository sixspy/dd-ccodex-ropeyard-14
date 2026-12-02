const { createApp, ref, computed } = Vue;

createApp({
  components: {
    ViewDashboard,
    ViewYarnDesk,
    ViewTwistBoard,
    ViewProofDesk,
    ViewReelBay,
    ViewCutShip,
    ViewStubsBridge,
    ViewAuditLog,
    ViewHandbook,
  },
  setup() {
    const user = ref(null);
    const page = ref("dashboard");
    const msg = ref("");
    const loginForm = ref({ username: "foreman", password: "rope-demo" });

    const pages = [
      { id: "dashboard", name: "总览" },
      { id: "yarn", name: "纱锭配组" },
      { id: "twist", name: "捻绳机次" },
      { id: "proof", name: "破断检台" },
      { id: "reel", name: "卷盘仓" },
      { id: "cut", name: "裁切发运" },
      { id: "stubs", name: "空桩桥" },
      { id: "audit", name: "审计" },
      { id: "handbook", name: "手册" },
    ];

    async function tryMe() {
      if (!RopeApi.getToken()) return;
      try {
        const r = await RopeApi.me();
        user.value = r.user;
      } catch (_) {
        RopeApi.setToken("");
        user.value = null;
      }
    }

    async function doLogin() {
      msg.value = "";
      try {
        const r = await RopeApi.login(loginForm.value.username, loginForm.value.password);
        RopeApi.setToken(r.token);
        user.value = r.user;
      } catch (e) {
        msg.value = e.message;
      }
    }

    async function doLogout() {
      try {
        await RopeApi.logout();
      } catch (_) {}
      RopeApi.setToken("");
      user.value = null;
    }

    tryMe();

    return { user, page, msg, loginForm, pages, doLogin, doLogout };
  },
  template: `
  <div>
    <div v-if="!user" class="login-box">
      <div class="brand">缆绳捻制台<small>其它垂类 · 缆绳索具捻制</small></div>
      <div class="row" style="flex-direction:column;align-items:stretch;margin-top:16px">
        <label>账号<input v-model="loginForm.username"/></label>
        <label>密码<input type="password" v-model="loginForm.password"/></label>
        <button class="btn" @click="doLogin">登录</button>
      </div>
      <div class="msg">{{ msg }}</div>
      <p style="color:#9aadc2;font-size:0.8rem">演示：foreman / rope-demo</p>
    </div>
    <div v-else>
      <div class="topbar">
        <div class="brand">缆绳捻制台<small>{{ user.display_name }} · {{ user.role }}</small></div>
        <div class="nav">
          <button v-for="p in pages" :key="p.id" :class="{active: page===p.id}" @click="page=p.id; msg=''">{{ p.name }}</button>
          <button class="btn secondary" @click="doLogout">退出</button>
        </div>
      </div>
      <div class="msg">{{ msg }}</div>
      <view-dashboard v-if="page==='dashboard'" @msg="msg=$event"/>
      <view-yarn-desk v-else-if="page==='yarn'" @msg="msg=$event"/>
      <view-twist-board v-else-if="page==='twist'" @msg="msg=$event"/>
      <view-proof-desk v-else-if="page==='proof'" @msg="msg=$event"/>
      <view-reel-bay v-else-if="page==='reel'" @msg="msg=$event"/>
      <view-cut-ship v-else-if="page==='cut'" @msg="msg=$event"/>
      <view-stubs-bridge v-else-if="page==='stubs'" @msg="msg=$event"/>
      <view-audit-log v-else-if="page==='audit'" @msg="msg=$event"/>
      <view-handbook v-else-if="page==='handbook'" @msg="msg=$event"/>
    </div>
  </div>`,
}).mount("#app");
