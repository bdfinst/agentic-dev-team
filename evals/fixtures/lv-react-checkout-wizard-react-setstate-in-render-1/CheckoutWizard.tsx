import { createContext, memo, useCallback, useEffect, useMemo, useRef, useState } from "react";

/** A three-step checkout form with a debounced address lookup and an autosaved draft. */

interface Address {
  line1: string;
  postcode: string;
}

interface Props {
  cartId: string;
  initial: Address;
  onComplete: (order: { cartId: string; address: Address }) => void;
  onCancel: () => void;
}

const StepContext = createContext({ step: 0, total: 3 });

const AddressHint = memo(function AddressHint({ lookup }: { lookup: { postcode: string } }) {
  const [hint, setHint] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/postcodes/${lookup.postcode}`, { signal: controller.signal })
      .then((response) => response.text())
      .then(setHint)
      .catch((error) => {
        if (error.name !== "AbortError") setHint("");
      });
    return () => controller.abort();
  }, [lookup]);

  return <small>{hint}</small>;
});

const StepButtons = memo(function StepButtons({ onNext, onBack }: { onNext: () => void; onBack: () => void }) {
  return (
    <div>
      <button onClick={onBack}>Back</button>
      <button onClick={onNext}>Next</button>
    </div>
  );
});

export function CheckoutWizard({ cartId, initial, onComplete, onCancel }: Props) {
  const [step, setStep] = useState(0);
  const [address, setAddress] = useState<Address>(initial);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const [idleSeconds, setIdleSeconds] = useState(0);
  const draftRef = useRef(address);

  useEffect(() => {
    draftRef.current = address;
  }, [address]);

  useEffect(() => {
    const timer = setTimeout(async () => {
      const response = await fetch(`/api/addresses?q=${encodeURIComponent(address.line1)}`);
      setSuggestions(await response.json());
    }, 300);
    return () => clearTimeout(timer);
  }, [address.line1]);

  useEffect(() => {
    const id = setInterval(() => {
      localStorage.setItem(`draft:${cartId}`, JSON.stringify(draftRef.current));
      setSavedAt(Date.now());
    }, 5000);
    return () => clearInterval(id);
  }, [cartId]);

  useEffect(() => {
    const id = setInterval(() => {
      setIdleSeconds((s) => s + 1);
    }, 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onCancel();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onCancel]);

  useEffect(() => {
    if (idleSeconds === 600) onCancel();
  }, [idleSeconds, onCancel]);

  useEffect(() => {
    setSuggestions((current) => current.filter((s) => s.startsWith(address.line1.slice(0, 1))));
  }, [address.line1]);

  const edit = (patch: Partial<Address>) => {
    setIdleSeconds(0);
    setAddress({ ...address, ...patch });
  };
  const complete = useCallback(() => onComplete({ cartId, address }), [cartId, address, onComplete]);
  const next = useCallback(() => setStep((s) => Math.min(s + 1, 2)), []);
  const back = useCallback(() => setStep((s) => Math.max(s - 1, 0)), []);
  const stepValue = useMemo(() => ({ step, total: 3 }), [step]);
  const lookup = useMemo(() => ({ postcode: address.postcode }), [address.postcode]);
  if (address.line1 === "" && suggestions.length > 0) setSuggestions([]);

  if (step === 2) {
    return (
      <StepContext.Provider value={stepValue}>
        <button onClick={complete}>Place order</button>
      </StepContext.Provider>
    );
  }

  return (
    <StepContext.Provider value={stepValue}>
      <input value={address.line1} onChange={(e) => edit({ line1: e.target.value })} />
      <input value={address.postcode} onChange={(e) => edit({ postcode: e.target.value })} />
      <AddressHint lookup={lookup} />
      <ul>
        {suggestions.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ul>
      {savedAt && <small>Draft saved</small>}
      <StepButtons onNext={next} onBack={back} />
    </StepContext.Provider>
  );
}
