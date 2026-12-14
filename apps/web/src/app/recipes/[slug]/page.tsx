import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { apiFetch } from "@/lib/api";
import type { RecipeDetail } from "@/lib/types";
import { RecipeDetailClient } from "./RecipeDetailClient";

export const dynamic = "force-dynamic";

async function fetchRecipe(slug: string): Promise<RecipeDetail | null> {
  try {
    return await apiFetch<RecipeDetail>(`/recipes/${encodeURIComponent(slug)}`, {
      cache: "no-store",
    });
  } catch {
    return null;
  }
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ slug: string }>;
}): Promise<Metadata> {
  const { slug } = await params;
  const recipe = await fetchRecipe(slug);
  if (!recipe) return { title: "未找到菜谱" };
  return {
    title: `${recipe.name}（${recipe.variant_name}）`,
    description: recipe.summary,
  };
}

export default async function RecipeDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const recipe = await fetchRecipe(slug);
  if (!recipe) notFound();

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Recipe",
    name: recipe.name,
    description: recipe.summary,
    recipeCuisine: recipe.cuisine,
    totalTime: `PT${recipe.time_minutes}M`,
    recipeYield: `${recipe.servings}人份`,
    recipeIngredient: [
      ...recipe.ingredients.map((i) => `${i.name} ${i.amount}`.trim()),
      ...recipe.seasonings.map((i) => `${i.name} ${i.amount}`.trim()),
    ],
    recipeInstructions: recipe.steps.map((s) => ({
      "@type": "HowToStep",
      text: s.instruction,
    })),
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
      />
      <RecipeDetailClient recipe={recipe} />
    </>
  );
}
