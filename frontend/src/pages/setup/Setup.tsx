import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/button";

export function Setup({ onSave }: { onSave: (name: string, email: string) => Promise<void> }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setPending(true);
    setError("");
    try {
      await onSave(String(data.get("name")), String(data.get("email")));
    } catch (error) {
      setError(error instanceof Error ? error.message : "Speichern fehlgeschlagen.");
    } finally {
      setPending(false);
    }
  }

  return <section className="panel" aria-labelledby="setup-title">
    <p className="eyebrow">ERSTEINRICHTUNG</p>
    <h1 id="setup-title">Dein Zugang zu den Originaldaten.</h1>
    <p className="description">Die SEC verlangt bei automatisierten Abfragen einen Namen und eine Kontakt-E-Mail. Deine Angaben bleiben lokal gespeichert und werden als Kennung an die SEC gesendet. Kein Konto, kein API-Key.</p>
    <form onSubmit={submit}>
      <label htmlFor="name">Name oder Organisation</label>
      <input id="name" name="name" autoComplete="name" maxLength={200} required />
      <label htmlFor="email">Kontakt-E-Mail</label>
      <input id="email" name="email" type="email" autoComplete="email" maxLength={200} required />
      {error && <p role="alert">{error}</p>}
      <Button type="submit" disabled={pending}>{pending ? "Wird gespeichert …" : "Lokal speichern"}</Button>
    </form>
  </section>;
}
