import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";

/** A product search box with a debounced query, cancellable requests and client-side filters. */

interface Product {
  sku: string;
  name: string;
  price: number;
  category: string;
}

interface Filters {
  category: string | null;
  maxPrice: number;
}

interface Props {
  endpoint: string;
  initialQuery: string;
  onSelect: (product: Product) => void;
}

const ResultList = memo(function ResultList({
  products,
  filters,
  onSelect,
}: {
  products: Product[];
  filters: Filters;
  onSelect: (product: Product) => void;
}) {
  const [shown, setShown] = useState<Product[]>([]);

  useEffect(() => {
    setShown(products.filter((p) => p.price <= filters.maxPrice));
  }, [products, filters]);

  return (
    <ul>
      {shown.map((p) => (
        <li key={p.sku} onClick={() => onSelect(p)}>
          {p.name} ({p.price})
        </li>
      ))}
    </ul>
  );
});

export function SearchResults({ endpoint, initialQuery, onSelect }: Props) {
  const [query, setQuery] = useState(initialQuery);
  const [debounced, setDebounced] = useState(initialQuery);
  const [products, setProducts] = useState<Product[]>([]);
  const [category, setCategory] = useState<string | null>(null);
  const [maxPrice, setMaxPrice] = useState(100);
  const [slowSeconds, setSlowSeconds] = useState(0);
  const [loading, setLoading] = useState(false);
  const requests = useRef(0);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(query), 250);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    fetch(`${endpoint}?q=${encodeURIComponent(debounced)}`, { signal: controller.signal })
      .then((response) => response.json())
      .then((body: Product[]) => {
        setProducts(body);
        setLoading(false);
      })
      .catch((error) => {
        if (error.name !== "AbortError") setLoading(false);
      });
    return () => {
      controller.abort();
    };
  }, [endpoint, debounced]);

  useEffect(() => {
    if (!loading) {
      setSlowSeconds(0);
      return;
    }
    const id = setInterval(() => {
      setSlowSeconds((s) => s + 1);
    }, 1000);
    return () => clearInterval(id);
  }, [loading]);

  useEffect(() => {
    requests.current += 1;
    document.title = `Search (${requests.current})`;
  }, [debounced]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "/" && !(event.target instanceof HTMLInputElement)) setQuery("");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const filters = useMemo(() => ({ category, maxPrice }), [category, maxPrice]);
  const categories = useMemo(() => [...new Set(products.map((p) => p.category))], [products]);
  const cheapest = useMemo(() => Math.min(...products.map((p) => p.price), maxPrice), [products, maxPrice]);
  if (maxPrice < cheapest) setMaxPrice(cheapest);
  const handleSelect = useCallback((product: Product) => onSelect(product), [onSelect]);

  return (
    <section>
      <input value={query} onChange={(event) => setQuery(event.target.value)} />
      <select value={category ?? ""} onChange={(event) => setCategory(event.target.value || null)}>
        <option value="">All</option>
        {categories.map((c) => (
          <option key={c}>{c}</option>
        ))}
      </select>
      <input type="range" max={cheapest * 4} value={maxPrice} onChange={(event) => setMaxPrice(Number(event.target.value))} />
      {slowSeconds > 3 && <p>Still searching ({slowSeconds}s)</p>}
      <ResultList products={products} filters={filters} onSelect={handleSelect} />
    </section>
  );
}
