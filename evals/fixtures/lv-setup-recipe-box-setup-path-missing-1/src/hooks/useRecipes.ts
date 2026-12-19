import { useEffect, useState } from "react";

export function useRecipes(): string[] {
  const [titles, setTitles] = useState<string[]>([]);
  useEffect(() => {
    setTitles(JSON.parse(localStorage.getItem("recipes") ?? "[]"));
  }, []);
  return titles;
}
