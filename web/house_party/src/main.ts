import { createApp } from "vue";
import "vue-sonner/style.css";
import App from "@/App.vue";
import api from "@/plugins/api";
import { EventType } from "@/plugins/api/interfaces";
import { signIn } from "@/plugins/auth";
import { loadLocale } from "@/plugins/i18n";
import "@/styles/style.css";

void loadLocale().then(() => {
  createApp(App).mount("#app");
  api.subscribe(EventType.CONNECTED, () => void signIn());
  api.connect();
});
