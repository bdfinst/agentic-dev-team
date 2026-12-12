type Props = { title: string; servings: number };

export function RecipeCard({ title, servings }: Props) {
  return (
    <article>
      <h2>{title}</h2>
      <p>Serves {servings}</p>
    </article>
  );
}
