import { createApp } from "vue";
import "vue-sonner/style.css";
import App from "@/App.vue";
import { loadLocale } from "@/plugins/i18n";
import "@/styles/style.css";

void loadLocale().then(() => createApp(App).mount("#app"));
