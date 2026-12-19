import { createRouter, createWebHistory } from "vue-router";
import Home from "./views/Home.vue";
import Order from "./views/Order.vue";

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", component: Home },
    { path: "/login", component: () => import("./views/Login.vue") },
    { path: "/orders/:id", component: Order },
  ],
});
