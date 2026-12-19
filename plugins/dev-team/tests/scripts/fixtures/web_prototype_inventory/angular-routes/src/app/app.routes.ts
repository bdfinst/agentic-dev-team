import { Routes } from "@angular/router";
import { HomeComponent } from "./home.component";
import { OrderComponent } from "./order.component";

export const routes: Routes = [
  { path: "", component: HomeComponent },
  { path: "login", loadComponent: () => import("./login.component").then((m) => m.LoginComponent) },
  { path: "orders/:id", component: OrderComponent },
];
