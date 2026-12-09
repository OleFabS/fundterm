import { copy } from "../../text";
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
      setError(error instanceof Error ? error.message : copy.saveFailed);
    } finally {
      setPending(false);
    }
  }

  return <section className="panel" aria-labelledby="setup-title">
    <p className="eyebrow">{copy.firstTimeSetup}</p>
    <h1 id="setup-title">{copy.setUpSecAccess}</h1>
    <p className="description">{copy.theSecRequiresANameAndContactEmailForAutomatedRequestsFundtermStoresTheseLocallyAndSendsThemToTheSecAsTheUserAgent}</p>
    <form onSubmit={submit}>
      <label htmlFor="name">{copy.nameOrOrganization}</label>
      <input id="name" name="name" autoComplete="name" maxLength={200} required />
      <label htmlFor="email">{copy.contactEmail}</label>
      <input id="email" name="email" type="email" autoComplete="email" maxLength={200} required />
      {error && <p role="alert">{error}</p>}
      <Button type="submit" disabled={pending}>{pending ? copy.saving : copy.saveLocally}</Button>
    </form>
  </section>;
}
