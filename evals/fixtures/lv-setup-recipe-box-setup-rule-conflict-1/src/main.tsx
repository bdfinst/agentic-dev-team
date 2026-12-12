import { createRoot } from "react-dom/client";

import { RecipeCard } from "./components/RecipeCard";

createRoot(document.getElementById("root")!).render(
  <RecipeCard title="Lemon tart" servings={6} />,
);
